"""Generate scene-aware motion-graphic plans with Gemini.

Gemini authors the drawings; Pillow renders them deterministically.

Every video gets a mix of slide types, chosen per scene:
- large:  an explanatory illustration that replaces the product image and is
          the main visual of the slide (at least two per video);
- filler: a small illustration placed in genuinely empty space beside the
          product image, complementing it;
- none:   an ordinary image and/or text slide (most slides can stay this way).

For each drawing Gemini first states its concept (what is shown, which named
components, what happens) and then draws it. Drawings are checked against
the product and scene text, repaired where the fix is mechanical, and
rejected when they would be generic, ungrounded, messy or overlapping.
"""

import json
import math
import re

from PIL import Image

from models.storyboard import MotionGraphicsPlan
from services.asset_manager import IMAGE_DIR
from services.llm_manager import generate_content


GEMINI_ATTEMPTS = 5
FILLER_ATTEMPTS = 3

# Layouts that reserve a dedicated panel, and that panel as a fraction of the
# frame. A large illustration is drawn in exactly this panel.
PANEL_AREAS = {
    "split_left": {"x": 0.0, "y": 0.0, "width": 0.55, "height": 1.0},
    "split_right": {"x": 0.45, "y": 0.0, "width": 0.55, "height": 1.0},
    "square_split_left": {"x": 0.0, "y": 0.0, "width": 0.52, "height": 1.0},
    "square_split_right": {"x": 0.48, "y": 0.0, "width": 0.52, "height": 1.0},
    "square_split_cards": {"x": 0.0, "y": 0.0, "width": 0.54, "height": 1.0},
    "landscape_split_left": {"x": 0.0, "y": 0.0, "width": 0.60, "height": 1.0},
    "landscape_split_right": {"x": 0.40, "y": 0.0, "width": 0.60, "height": 1.0},
    "landscape_split_cards": {"x": 0.0, "y": 0.0, "width": 0.43, "height": 1.0},
    "portrait_image_text_rows": {"x": 0.0, "y": 0.0, "width": 0.40, "height": 1.0},
    "image_top": {"x": 0.0, "y": 0.0, "width": 1.0, "height": 0.55},
    "image_bottom": {"x": 0.0, "y": 0.45, "width": 1.0, "height": 0.55},
    "square_stack": {"x": 0.0, "y": 0.0, "width": 1.0, "height": 0.50},
    "landscape_image_banner": {"x": 0.0, "y": 0.0, "width": 1.0, "height": 0.56},
    "portrait_stack": {"x": 0.0, "y": 0.0, "width": 1.0, "height": 0.48},
    "portrait_split_cards": {"x": 0.0, "y": 0.0, "width": 1.0, "height": 0.43},
}

FRAME_SIZES = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (720, 720)}

# Limits for a drawing.
LARGE_RULES = {
    # Eight distinct objects can pass: six visual shapes plus two component labels.
    # Two labels are sufficient when they identify two real, scene-grounded parts.
    "min_objects": 8, "max_objects": 60, "min_shapes": 6, "min_labels": 2,
    "min_components": 2, "label_chars": 44, "max_labels": 14,
}
FILLER_RULES = {
    "min_objects": 5, "max_objects": 25, "min_shapes": 3, "min_labels": 1,
    "min_components": 1, "label_chars": 28, "max_labels": 3,
}
MAX_FRAME_OBJECTS = 24

# Free space a filler needs (fraction of the frame) and the most it may use.
FILLER_MIN_FREE = (0.16, 0.14)
FILLER_MAX_SIZE = (0.40, 0.34)

STOPWORDS = {
    "a", "an", "the", "and", "or", "to", "of", "in", "on", "at", "for",
    "with", "by", "is", "are", "vs", "per", "via", "from", "into",
}
GENERIC_LABELS = {
    "input", "output", "system", "component", "node", "block", "module",
    "item", "step", "stage", "box", "thing", "process", "data", "object",
    "element", "label", "text",
}


def _image_for_scene(filename: str | None):
    """Load a scene image for Gemini to inspect."""
    if not filename:
        return None

    path = IMAGE_DIR / filename

    try:
        if not path.is_file():
            return None

        if path.resolve().parent != IMAGE_DIR.resolve():
            return None

        with Image.open(path) as image:
            image = image.convert("RGB")
            image.thumbnail((900, 900))
            return image.copy()

    except Exception as error:
        print(
            f"Could not load animation reference image "
            f"{filename}: {error}"
        )
        return None


def _parse_json_response(response: str) -> dict:
    """Parse Gemini's JSON response."""
    text = str(response or "").strip()

    text = re.sub(
        r"^```(?:json)?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\s*```$", "", text)

    try:
        data = json.loads(text)

    except json.JSONDecodeError as error:
        raise ValueError(
            "Gemini returned invalid motion-graphics JSON."
        ) from error

    if not isinstance(data, dict):
        raise ValueError("Motion-graphics response must be a JSON object.")

    if not isinstance(data.get("plans"), list):
        raise ValueError(
            "Motion-graphics response must contain a plans array."
        )

    return data


# ---------------------------------------------------------------------------
# Grounding: drawings may only say what the product and scene text say
# ---------------------------------------------------------------------------

def _stem(word: str) -> str:
    """Tiny plural stemmer so 'servers' and 'server' count as the same word."""
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]

    return word


def _words(text) -> list[str]:
    return [
        _stem(word)
        for word in re.findall(r"[a-z0-9]+", str(text or "").lower())
    ]


def _content_words(text) -> set[str]:
    return {word for word in _words(text) if word not in STOPWORDS}


def _scene_summary(scene) -> str:
    """Create a concise description of the scene."""
    values = (
        scene.title,
        scene.caption,
        " ".join(scene.points or []),
        scene.narration,
    )

    return " ".join(
        str(value or "").strip()
        for value in values
        if str(value or "").strip()
    )


def _product_words(product_data: dict) -> set[str]:
    texts = [
        product_data.get("product_name"),
        product_data.get("description"),
        product_data.get("target_audience"),
        *(product_data.get("features") or []),
    ]

    words = set()

    for text in texts:
        words.update(_words(text))

    return words


# ---------------------------------------------------------------------------
# Repair: fix mechanical mistakes instead of discarding a good drawing
# ---------------------------------------------------------------------------

def _clamp_number(value, low, high, default):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default

    if not math.isfinite(number):
        return default

    return max(low, min(high, number))


def _repair_element(element: dict) -> dict | None:
    """Make one drawing object schema-safe, in area-local coordinates."""
    if not isinstance(element, dict):
        return None

    element = dict(element)
    raw_id = re.sub(r"[^a-zA-Z0-9_-]", "-", str(element.get("id", "")))[:48]

    if not raw_id:
        return None

    element["id"] = raw_id
    element["opacity"] = int(_clamp_number(element.get("opacity", 255), 0, 255, 255))
    element["corner_radius"] = _clamp_number(element.get("corner_radius", 0.008), 0, 0.05, 0.008)
    element["stroke_width"] = _clamp_number(element.get("stroke_width", 0.0025), 0, 0.02, 0.0025)
    element["font_size"] = _clamp_number(element.get("font_size", 0.022), 0.012, 0.08, 0.022)
    element["appear_at"] = _clamp_number(element.get("appear_at", 0), 0, 1, 0)

    for key in ("start_angle", "end_angle"):
        if key in element:
            element[key] = _clamp_number(element[key], -720, 720, 0)

    if isinstance(element.get("text"), str):
        element["text"] = element["text"].strip()[:120]

    bounds = element.get("bounds")

    if isinstance(bounds, dict):
        width = _clamp_number(bounds.get("width"), 0.005, 1.0, 0.1)
        height = _clamp_number(bounds.get("height"), 0.005, 1.0, 0.1)
        x = _clamp_number(bounds.get("x"), 0.0, 1.0, 0.0)
        y = _clamp_number(bounds.get("y"), 0.0, 1.0, 0.0)
        # keep the whole object inside the drawing area
        x = min(x, 1.0 - width)
        y = min(y, 1.0 - height)
        element["bounds"] = {
            "x": max(0.0, x), "y": max(0.0, y),
            "width": width, "height": height,
        }
    else:
        element.pop("bounds", None)

    points = element.get("points")

    if isinstance(points, list):
        element["points"] = [
            {
                "x": _clamp_number(p.get("x"), 0.0, 1.0, 0.0),
                "y": _clamp_number(p.get("y"), 0.0, 1.0, 0.0),
            }
            for p in points if isinstance(p, dict)
        ][:24]
    else:
        element.pop("points", None)

    return element


def _repair_plan_data(plan_data: dict) -> dict:
    """Mechanical clean-up of a plan written in area-local coordinates."""
    plan_data = dict(plan_data)

    statics_by_id = {}

    for element in plan_data.get("static_elements") or []:
        repaired = _repair_element(element)

        if repaired is not None:
            # One ID represents one visual object throughout the drawing.
            statics_by_id.setdefault(repaired["id"], repaired)

    statics = list(statics_by_id.values())
    plan_data["static_elements"] = statics

    frames = []

    for frame in plan_data.get("frames") or []:
        if not isinstance(frame, dict):
            continue

        elements = [
            repaired
            for repaired in (_repair_element(e) for e in frame.get("elements") or [])
            if repaired is not None
        ]
        frames.append({"time": frame.get("time", 0), "elements": elements})

    # Keyframe times: five frames always sit at the standard beats; other
    # counts are spread evenly unless the model already gave a valid timeline.
    if 5 <= len(frames) <= 8:
        times = [_clamp_number(f["time"], 0, 1, 0) for f in frames]
        valid = (
            abs(times[0]) < 1e-6 and abs(times[-1] - 1) < 1e-6
            and all(b > a for a, b in zip(times, times[1:]))
        )

        for index, frame in enumerate(frames):
            frame["time"] = (
                times[index] if valid and len(frames) != 5
                else index / (len(frames) - 1)
            )

    # An object missing from some frames is carried over, hidden, so it can
    # still move smoothly instead of failing the whole drawing.
    all_ids = []
    seen = {}

    for frame in frames:
        unique = {}
        for element in frame["elements"]:
            unique.setdefault(element["id"], element)
        frame["elements"] = list(unique.values())

        for element in frame["elements"]:
            if element["id"] not in seen:
                seen[element["id"]] = element
                all_ids.append(element["id"])

    static_ids = {element["id"] for element in statics}

    for frame in frames:
        present = {element["id"] for element in frame["elements"]}

        for element_id in all_ids:
            if element_id not in present:
                frame["elements"].append(dict(seen[element_id], opacity=0))

    # An animated object may not reuse a static object's ID.
    for frame in frames:
        frame["elements"] = [
            e for e in frame["elements"] if e["id"] not in static_ids
        ]

    plan_data["frames"] = frames

    concept = plan_data.get("concept")
    plan_data["concept"] = concept if isinstance(concept, dict) else {}

    return plan_data


def _localize(plan_data: dict, area: dict) -> dict:
    """Convert area-local (0..1) coordinates to frame coordinates."""
    ax, ay = float(area["x"]), float(area["y"])
    aw, ah = float(area["width"]), float(area["height"])

    def convert(element):
        element = dict(element)

        if element.get("bounds"):
            b = element["bounds"]
            element["bounds"] = {
                "x": ax + b["x"] * aw, "y": ay + b["y"] * ah,
                "width": b["width"] * aw, "height": b["height"] * ah,
            }

        if element.get("points"):
            element["points"] = [
                {"x": ax + p["x"] * aw, "y": ay + p["y"] * ah}
                for p in element["points"]
            ]

        return element

    result = dict(plan_data)
    result["static_elements"] = [
        convert(e) for e in plan_data.get("static_elements", [])
    ]
    result["frames"] = [
        {"time": f["time"], "elements": [convert(e) for e in f["elements"]]}
        for f in plan_data.get("frames", [])
    ]
    result["safe_area"] = dict(area)

    return result


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def _check_label(text: str, rules: dict, allowed: set[str]) -> None:
    words = _words(text)

    if not words:
        raise ValueError(f"Label '{text}' has no readable words.")

    if len(text) > rules["label_chars"]:
        raise ValueError(
            f"Label '{text}' is longer than {rules['label_chars']} characters."
        )

    if all(word in GENERIC_LABELS or word.isdigit() for word in words):
        raise ValueError(
            f"Label '{text}' is generic. Name the real component from the "
            "scene instead."
        )

    invented = []

    for position, word in enumerate(words):
        if word in allowed or word in STOPWORDS:
            continue

        # "Server 3", "Spine 2": a small number that merely counts instances
        # of a supported word is not an invented figure.
        counts_instances = (
            word.isdigit()
            and len(word) <= 2
            and 1 <= int(word) <= 12
            and position > 0
            and words[position - 1] in allowed
            and not words[position - 1].isdigit()
        )

        if not counts_instances:
            invented.append(word)

    if invented:
        raise ValueError(
            f"Label '{text}' uses words that are not in the product or scene "
            f"text ({', '.join(invented[:3])}). Use only supplied wording."
        )


def _boxes_overlap(first, second) -> float:
    """Overlap area as a share of the smaller box."""
    ow = min(first[2], second[2]) - max(first[0], second[0])
    oh = min(first[3], second[3]) - max(first[1], second[1])

    if ow <= 0 or oh <= 0:
        return 0.0

    smaller = min(
        (first[2] - first[0]) * (first[3] - first[1]),
        (second[2] - second[0]) * (second[3] - second[1]),
    )

    return ow * oh / smaller if smaller > 0 else 0.0


def _validate_plan_for_scene(
    raw_plan: dict,
    scene_duration: float,
    area: dict | None = None,
    mode: str = "large",
    allowed_words: set[str] | None = None,
    scene_words: set[str] | None = None,
) -> MotionGraphicsPlan:
    """Repair, convert and validate one LLM-authored drawing.

    raw_plan uses area-local coordinates (0..1 inside the drawing area).
    """
    if not isinstance(raw_plan, dict):
        raise ValueError("Animation plan must be a JSON object.")

    if raw_plan.get("enabled") is False:
        return MotionGraphicsPlan(
            enabled=False,
            reason=str(raw_plan.get("reason", "")),
            placement=mode,
        )

    if area is None:
        raise ValueError("No drawing area is available for this scene.")

    rules = LARGE_RULES if mode == "large" else FILLER_RULES
    allowed_words = allowed_words or set()
    scene_words = scene_words or set()

    repaired = _repair_plan_data(raw_plan)
    plan_data = _localize(repaired, area)
    plan_data["enabled"] = True
    plan_data["placement"] = mode
    plan_data["duration_seconds"] = float(scene_duration)
    plan_data.setdefault("reason", "")

    plan = MotionGraphicsPlan.model_validate(plan_data)

    frames = list(plan.frames)
    statics = list(plan.static_elements)

    if not 5 <= len(frames) <= 8:
        raise ValueError(
            f"A drawing needs 5 to 8 keyframes; {len(frames)} were provided."
        )

    times = [float(f.time) for f in frames]

    if abs(times[0]) > 1e-4 or abs(times[-1] - 1) > 1e-4:
        raise ValueError("Keyframes must start at time 0 and end at time 1.")

    for frame_number, frame in enumerate(frames, start=1):
        if len(frame.elements) > MAX_FRAME_OBJECTS:
            raise ValueError(
                f"Keyframe {frame_number} lists {len(frame.elements)} objects; "
                f"list at most {MAX_FRAME_OBJECTS} moving objects per keyframe "
                "and put everything that stays still in static_elements."
            )

    animated_ids = {e.id for e in frames[0].elements}
    all_ids = animated_ids | {e.id for e in statics}

    for frame in frames[1:]:
        if {e.id for e in frame.elements} != animated_ids:
            raise ValueError(
                "Every keyframe must list the same moving-object IDs."
            )

    if len(all_ids) < rules["min_objects"]:
        raise ValueError(
            f"The drawing has {len(all_ids)} objects; a recognisable "
            f"illustration needs at least {rules['min_objects']}."
        )
    if len(all_ids) > rules["max_objects"]:
        raise ValueError(
            f"The drawing has {len(all_ids)} objects; keep it to at most "
            f"{rules['max_objects']} distinct objects."
        )

    kinds = {}

    for frame in frames:
        for element in frame.elements:
            if kinds.setdefault(element.id, element.kind) != element.kind:
                raise ValueError(
                    f"Drawing '{element.id}' changes kind between keyframes."
                )

    # Count each distinct object once, even if a malformed response repeated
    # an ID in a static list and a keyframe.
    everything_by_id = {}
    for element in statics + list(frames[0].elements):
        everything_by_id.setdefault(element.id, element)
    everything = list(everything_by_id.values())
    shapes = [e for e in everything if e.kind != "text"]

    if len(shapes) < rules["min_shapes"]:
        raise ValueError(
            f"Draw the subject itself: at least {rules['min_shapes']} visual "
            "objects (shapes, lines, arcs) besides labels are required."
        )

    texts = {e.text.strip() for frame in frames for e in frame.elements
             if e.kind == "text"} | {e.text.strip() for e in statics
                                     if e.kind == "text"}

    if len(texts) < rules["min_labels"]:
        raise ValueError(
            f"The drawing needs at least {rules['min_labels']} meaningful "
            "labels naming its real components."
        )

    if len(texts) > rules["max_labels"]:
        raise ValueError(
            f"Too many labels ({len(texts)}); keep at most {rules['max_labels']}."
        )

    for text in texts:
        _check_label(text, rules, allowed_words)

    # --- the concept ties the drawing to the actual scene ----------------
    concept = plan.concept
    subject = str(concept.get("subject", "")).strip()
    action = str(concept.get("action", "")).strip()
    components = [
        str(c).strip() for c in (concept.get("components") or [])
        if str(c).strip()
    ]

    if len(subject) < 3 or len(action) < 3:
        raise ValueError(
            "State the concept first: subject, components and action."
        )

    if not rules["min_components"] <= len(components) <= 8:
        raise ValueError(
            f"concept.components must name {rules['min_components']} to 8 "
            "real components from the scene."
        )

    for component in components:
        if not _content_words(component) <= allowed_words:
            raise ValueError(
                f"Component '{component}' is not supported by the product "
                "or scene text."
            )

    scene_specific = [
        c for c in components if _content_words(c) & scene_words
    ]

    if len(scene_specific) < rules["min_components"]:
        # Some storyboard scenes describe a benefit or experience without
        # repeating the physical feature names. Components are already checked
        # against the supplied product/scene vocabulary above, so use those
        # grounded product components instead of rejecting a useful drawing.
        product_grounded = [
            component for component in components
            if _content_words(component) <= allowed_words
        ]
        if len(product_grounded) < rules["min_components"]:
            raise ValueError(
                "The illustration could not be grounded in the supplied "
                "scene or product details."
            )
        print(
            "Motion graphics: using product-grounded component names because "
            "the scene text does not explicitly name enough components."
        )

    # Labels must identify different named components, not merely repeat
    # two labels that both refer to the same component.
    labeled_components = {
        index
        for index, component in enumerate(components)
        if any(
            _content_words(label) & _content_words(component)
            for label in texts
        )
    }

    if len(labeled_components) < rules["min_components"]:
        raise ValueError(
            "Add meaningful labels for at least "
            f"{rules['min_components']} different real components from the "
            "scene so the viewer can recognise the illustrated parts."
        )

    # --- it must actually move or build up ---------------------------------
    moved = 0
    first, last = frames[0], frames[-1]

    for element in first.elements:
        mid = [
            f_el for f in frames for f_el in f.elements if f_el.id == element.id
        ]
        spans = []

        for a in mid:
            for b in mid:
                if a.bounds and b.bounds:
                    spans.append(max(
                        abs(a.bounds.x - b.bounds.x),
                        abs(a.bounds.y - b.bounds.y),
                        abs(a.bounds.width - b.bounds.width),
                        abs(a.bounds.height - b.bounds.height),
                    ))
                elif a.points and len(a.points) == len(b.points):
                    spans.append(max(
                        max(abs(p.x - q.x), abs(p.y - q.y))
                        for p, q in zip(a.points, b.points)
                    ))

                if a.opacity != b.opacity or a.text != b.text:
                    spans.append(0.02)

        if spans and max(spans) > 0.008:
            moved += 1

    reveal_stages = len({round(float(e.appear_at), 1) for e in statics})

    if mode == "large" and moved < 1:
        raise ValueError(
            "A large illustration needs at least one object that moves or "
            "changes to show the action described in the scene (for example "
            "a packet, signal or item travelling along a drawn path)."
        )

    if mode == "filler" and moved < 1 and reveal_stages < 2:
        raise ValueError(
            "The small illustration does not move or build up. Animate the "
            "idea (a level rising, waves spreading, an item travelling)."
        )

    # --- labels must not collide (messy slides) ---------------------------
    final_texts = [
        (e.bounds.x, e.bounds.y, e.bounds.x + e.bounds.width,
         e.bounds.y + e.bounds.height, e.text)
        for e in list(statics) + list(last.elements)
        if e.kind == "text" and e.bounds and e.opacity > 40
    ]

    for i, a in enumerate(final_texts):
        for b in final_texts[i + 1:]:
            if a[4] != b[4] and _boxes_overlap(a[:4], b[:4]) > 0.25:
                raise ValueError(
                    f"Labels '{a[4]}' and '{b[4]}' overlap. Give each label "
                    "its own clear space."
                )

    return plan


def _plan_visual_signature(plan: MotionGraphicsPlan) -> str:
    """Geometry-only signature so duplicate compositions are rejected."""
    def geometry(element):
        return {
            "kind": element.kind,
            "bounds": (
                {k: round(v, 3) for k, v in element.bounds.model_dump().items()}
                if element.bounds else None
            ),
            "points": [
                {"x": round(p.x, 3), "y": round(p.y, 3)}
                for p in element.points
            ],
        }

    return json.dumps(
        {
            "static": [geometry(e) for e in plan.static_elements],
            "frames": [
                [geometry(e) for e in frame.elements] for frame in plan.frames
            ],
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def _apply_user_animation_color(plan: MotionGraphicsPlan, product) -> MotionGraphicsPlan:
    """Remember the user's animation colour; the renderer applies it.

    Colours are resolved at render time against the real background, so the
    drawing keeps its light/dark hierarchy and stays legible. A colour equal
    to the style's default accent is left unset so later palette edits still
    apply.
    """
    selected = str(getattr(product, "animation_color", "auto") or "auto").strip()

    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", selected):
        return plan

    try:
        from services.video_renderer import resolve_style

        theme = resolve_style(
            getattr(product, "video_style", "Modern"),
            getattr(product, "tone", None),
        )
        default = "#{:02X}{:02X}{:02X}".format(*theme["accent"])

        if selected.upper() == default:
            return plan

    except Exception:
        pass

    plan.accent_color = selected.upper()

    return plan


def _active_scene_count(
    plans: dict[int, MotionGraphicsPlan],
) -> int:
    """Count scenes with an enabled drawing."""
    return sum(
        1
        for plan in plans.values()
        if plan.enabled and (plan.frames or plan.elements)
    )


def _attach_plans(
    scenes: list,
    plans: dict[int, MotionGraphicsPlan],
):
    """Attach validated plans to the storyboard scenes."""
    for index, scene in enumerate(scenes):
        scene.motion_graphics = plans.get(
            index,
            MotionGraphicsPlan(
                enabled=False,
                reason=(
                    "This slide keeps its normal image/text layout."
                ),
                elements=[],
            ),
        )


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

_TOOLKIT = """
DRAWING TOOLKIT (how to draw recognisable things from the available objects):
- Equipment / devices (switch, router, laptop, phone, appliance, machine):
  a rounded_rect chassis, then the real front-panel details as many small
  rect/ellipse objects (a row of ports, buttons, vents, a screen, status
  LEDs), a model label, and cables as polyline objects leaving real ports.
- Racks / servers / stacks: a tall rounded_rect frame with several stacked
  rect trays, tiny ellipse LEDs, thin vent lines.
- Earbuds / headphones / speakers: ellipse earbuds with a short rounded_rect
  stem, a charging case (rounded_rect with a lid line and a small LED), an
  ear-cup as two nested ellipses. Sound or Bluetooth = three concentric arc
  objects of growing size that fade in one after another.
- Noise cancellation: an incoming zig-zag polyline, a mirrored polyline, and
  a flat line where they cancel.
- Battery / charging / power: rounded_rect body, a small rect cap, an inner
  rect whose width grows (the charge level), a polygon bolt.
- Phone / app / dashboard UI: rounded_rect device, a header bar, several list
  rows as rounded_rect, one highlighted row, a tap ripple (ellipse + arc).
- Cloud / network / connectivity: a cloud from 3 to 4 overlapping ellipses,
  device icons, ellipse nodes, line links, small ellipse packets moving
  along the links.
- Process / pipeline / workflow: stage rounded_rects with a tiny icon each,
  arrows between them, an item (ellipse or rect) that travels through the
  stages and lights each one up as it passes.
- Security: a polygon shield, a lock (rounded_rect + arc), a checkmark
  polyline that draws on.
- Gauge / meter: an arc track, a second arc whose end_angle grows, a needle
  line. Charts and numbers only when the source supplies the values.
- Anything else: build a simplified silhouette of the real object from
  polygons and rounded shapes, then show what it does.
Moving things (packets, signals, items, needles, fill levels, waves) are the
point of the animation: they must travel along a path that is drawn.
"""

_ROLES = """
COLOUR ROLES (never use hex colours; the renderer maps roles to the slide's
real palette and background so everything stays legible):
- stroke_role / fill_role: accent (main outlines, active paths), highlight
  (moving signal, packet, alert, key LED), surface (component body),
  surface_alt (secondary body, inactive part), text (labels), muted
  (secondary lines, captions).
- Give every filled shape a fill_role and a stroke_role. Labels use
  stroke_role "text" (or "muted" for captions).
"""

_FORMAT = """
OUTPUT FORMAT (JSON only). Write "concept" FIRST, then draw:
{
  "plans": [
    {
      "scene_index": <the scene's index>,
      "enabled": true,
      "reason": "one sentence on what the viewer will understand",
      "concept": {
        "subject": "the real thing being drawn",
        "components": ["named parts, using words from the scene or product"],
        "action": "what visibly happens, step by step",
        "outcome": "the result the viewer should take away"
      },
      "static_elements": [
        {"id": "unique-id", "kind": "rounded_rect",
         "bounds": {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.2},
         "fill_role": "surface", "stroke_role": "accent",
         "stroke_width": 0.003, "appear_at": 0.0},
        {"id": "unique-label-id", "kind": "text",
         "bounds": {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.06},
         "text": "label", "stroke_role": "text", "font_size": 0.026,
         "bold": true, "appear_at": 0.1}
      ],
      "frames": [
        {"time": 0.0, "elements": [
          {"id": "moving-id", "kind": "ellipse",
           "bounds": {"x": 0.1, "y": 0.5, "width": 0.03, "height": 0.03},
           "fill_role": "highlight", "opacity": 0}
        ]},
        ... 5 to 8 frames at increasing times from 0.0 to 1.0 ...
      ]
    }
  ]
}
Object fields: id, kind (line, polyline, arrow, polygon, rect, rounded_rect,
ellipse, arc, text), bounds {x,y,width,height} for rect, rounded_rect,
ellipse, arc and text, points [{x,y}, ...] for line, polyline, arrow and
polygon, text, fill_role, stroke_role, stroke_width, font_size,
corner_radius, opacity (0-255), bold, align (left/center/right), and for arc
start_angle / end_angle in degrees (0 = right, clockwise).
"""


def _drawing_geometry_notes(area_px: tuple[int, int], frame: tuple[int, int]) -> str:
    short_edge = min(frame)

    return f"""
DRAWING AREA AND COORDINATES:
- Everything is drawn inside ONE area of {area_px[0]} x {area_px[1]} px.
- x, y, width, height and every point are fractions (0.0-1.0) of THIS AREA,
  not of the whole slide. (0,0) is the area's top-left corner.
- Keep proportions true: a circle needs height = width x {area_px[0]}/{area_px[1]}
  ({area_px[0] / area_px[1]:.2f}). A square needs the same ratio.
- font_size and stroke_width are fractions of {short_edge} px: font_size 0.026
  is about {0.026 * short_edge:.0f} px text, stroke_width 0.003 about
  {0.003 * short_edge:.1f} px. Use font_size 0.022-0.034 for labels.
- A label of n characters needs a text box about n x font_size x
  {short_edge} x 0.56 / {area_px[0]} wide (as an area fraction). Make boxes
  big enough and keep labels from overlapping each other.
- Leave an even margin of about 0.04 inside the area. Space parts so the
  drawing is clean, never crowded.
"""


def _large_prompt(product_data, scene_context, product, area_px, frame) -> str:
    return f"""
You are a senior motion-graphics illustrator making an explanatory slide for
a product video. Your job is to DRAW what the scene is about, so that a
viewer understands it from the picture alone, not from the words.

PRODUCT CONTEXT (SOURCE OF TRUTH):
{json.dumps(product_data, ensure_ascii=False, indent=2)}

THE SCENE (one scene; return exactly one enabled plan for it):
{json.dumps(scene_context, ensure_ascii=False, indent=2)}

HOW TO WORK:
1. Read the scene's title, caption, points and narration. Decide what the
   viewer should SEE: the real object, system or situation the scene talks
   about, and the one thing that happens in it.
2. Write the concept: subject, the named components (words taken from the
   scene or product), the action and the outcome.
3. Draw that subject itself, with recognisable parts and details, then
   animate the action along drawn paths. This slide replaces the product
   image, so the illustration is the main visual: use the whole area.
4. Build it in beats: the subject appears, its parts are revealed one after
   another (static_elements with growing appear_at), the action runs (moving
   objects in the keyframes), and the outcome is shown clearly at the end.

STRICT RULES:
- Labels name real components using only words that appear in the product
  context or the scene text. Never invent specifications, numbers, models,
  components or claims. Never label things "input", "output", "system",
  "component" or "step".
- Do NOT draw a generic "box - line - box" diagram, floating nodes, a bare
  waveform, a zig-zag, or decorative circles as the explanation. If two
  scenes of a video were drawn alike, one of them is wrong. Draw THIS
  scene's own subject.
- Charts, gauges and figures only with values given in the source.
- Do not show the slide title or bullet text again; the slide already has it.
- Use 8 to 60 distinct objects in total for a detailed drawing, including
  at least 6 visual shapes and at least 2 meaningful component labels. Each
  label must identify a different real component named in concept.components.
  Add more labels only when they genuinely help explain the drawing. Declare
  everything that stays still once in static_elements; list only objects that
  move or change in the keyframes (at most 24 per keyframe).
- Use 5 to 8 keyframes at times from 0.0 to 1.0. Every keyframe lists the SAME
  moving-object ids (use opacity 0 while an object is not yet visible).
- Moving objects must follow a path that is drawn (a cable, link, belt,
  arrow, wave), and stay inside the area.
- The drawing is shown for {scene_context[0]['duration_seconds']:.1f} s: the
  keyframes play over the first 80 percent and the final state is held.
{_drawing_geometry_notes(area_px, frame)}{_TOOLKIT}{_ROLES}
STYLE: video style {getattr(product, 'video_style', 'Modern')}, tone
{getattr(product, 'tone', 'Professional')}. Keep a restrained look: few
colours, consistent line weights, clear hierarchy.
{_FORMAT}
"""


def _filler_prompt(product_data, scene_context, product, area_px, frame) -> str:
    return f"""
You are a senior motion-graphics illustrator. This slide shows a product
image. Add one SMALL supporting illustration in the empty space beside it: a
mini visual that adds meaning to what the slide says, without competing with
the product image or the slide's text.

PRODUCT CONTEXT (SOURCE OF TRUTH):
{json.dumps(product_data, ensure_ascii=False, indent=2)}

THE SCENE (one scene; the reference image shows what is already on the slide):
{json.dumps(scene_context, ensure_ascii=False, indent=2)}

WHAT TO DRAW:
- Pick the single idea of this scene that can be shown as a small picture:
  for example a battery filling up, Bluetooth waves reaching a phone, a
  signal travelling a short path, a gauge, a lock closing. Draw a simple
  icon-like picture of THAT idea with a little movement, plus one or two
  very short labels (at most 3 words each, using only words from the product
  or scene text).
- First write the concept (subject, components, action, outcome), then draw.
- If nothing in this scene can honestly be shown as a small picture, return
  {{"plans": [{{"scene_index": {scene_context[0]['scene_index']}, "enabled": false, "reason": "..."}}]}}.

STRICT RULES:
- Small, calm and uncluttered: 5 to 25 distinct objects in total, including
  at least 3 visual shapes and 1 meaningful component label. Do not repeat the
  slide's title or bullets, and do not decorate with random circles or lines.
- Never invent specifications, numbers or claims; use only supplied wording.
- Everything that stays still goes in static_elements; only moving objects
  go in the keyframes (5 to 8 keyframes from time 0.0 to 1.0, the same ids
  in every keyframe, opacity 0 while not visible).
- The movement must show the idea (a fill level rising, waves spreading, an
  item travelling along a drawn path), not just blink.
{_drawing_geometry_notes(area_px, frame)}{_TOOLKIT}{_ROLES}
STYLE: video style {getattr(product, 'video_style', 'Modern')}, tone
{getattr(product, 'tone', 'Professional')}.
{_FORMAT}
"""


# ---------------------------------------------------------------------------
# Choosing which slides get what
# ---------------------------------------------------------------------------

_EXPLANATORY_TERMS = (
    "how it works", "workflow", "process flow", "mechanism",
    "data flow", "signal path", "signal", "sensor", "network",
    "integration", "step", "stages", "compare", "comparison",
    "cycle", "power flow", "energy flow", "transmission",
    "inside", "structure", "layers", "operation", "operates",
    "noise cancellation", "active noise cancellation",
    "bluetooth pairing", "pairing", "audio path", "sound waves",
    "microphone", "audio driver", "latency", "frequency",
    "battery", "charging", "charge cycle", "power delivery",
    "input signal", "output signal", "synchronization",
    "synchronisation", "data packet", "wireless connection",
)

_WIDE_TERMS = (
    "flow", "path", "network", "pipeline", "process", "steps", "stages",
    "compare", "comparison", "timeline", "architecture", "workflow",
    "fabric", "topology", "uplink", "routing",
)

_PANEL_LAYOUTS = set(PANEL_AREAS)


def _scene_context_text(scene) -> str:
    return " ".join(
        (scene.title, scene.caption, scene.narration, *(scene.points or []))
    ).lower()


def _explanatory_score(scene) -> int:
    context = _scene_context_text(scene)

    return sum(1 for term in _EXPLANATORY_TERMS if term in context)


def _prepare_large_animation_scenes(scenes: list, aspect_ratio: str) -> list[int]:
    """Select at least two explanatory scenes for a large illustration.

    Every non-CTA scene with concrete explanatory signals qualifies (there
    is no upper limit). If fewer than two qualify, the best-scoring scenes
    are added, spread across the timeline. All other scenes keep their normal
    image/text composition (or may receive a small filler).
    """
    if not scenes:
        return []

    eligible = [i for i, scene in enumerate(scenes) if not scene.is_call_to_action]

    if len(eligible) < 2:
        raise ValueError(
            "At least two non-CTA scenes are needed to create the required "
            "two context-specific motion graphics."
        )

    scores = {}
    fallback_scores = {}

    for index in eligible:
        score = _explanatory_score(scenes[index])
        scores[index] = score
        # An image-free slide is a sensible fallback target, but having no
        # image is not evidence that a scene has something to illustrate.
        fallback_scores[index] = score + (1 if not scenes[index].image_filename else 0)

    selected = [i for i in eligible if scores[i] >= 2]
    ranked = sorted(eligible, key=lambda i: (-fallback_scores[i], i))

    if len(selected) < 2:
        midpoint = (len(eligible) + 1) // 2
        first_half, second_half = eligible[:midpoint], eligible[midpoint:]

        if first_half:
            anchor = max(first_half, key=lambda i: (fallback_scores[i], -i))
            if anchor not in selected:
                selected.append(anchor)

        if second_half and len(selected) < 2:
            anchor = max(
                second_half,
                key=lambda i: (fallback_scores[i], abs(i - selected[0]), -i),
            )
            if anchor not in selected:
                selected.append(anchor)

        for index in ranked:
            if len(selected) >= min(2, len(eligible)):
                break
            if index not in selected:
                selected.append(index)

    selected = sorted(selected)

    side = {
        "1:1": ("square_split_left", "square_split_right"),
        "9:16": ("portrait_image_text_rows", "portrait_stack"),
    }.get(aspect_ratio, ("landscape_split_left", "landscape_split_right"))
    wide = {
        "1:1": "square_stack",
        "9:16": "portrait_stack",
    }.get(aspect_ratio, "landscape_image_banner")

    for order, scene_index in enumerate(selected):
        scene = scenes[scene_index]

        if scene.layout in _PANEL_LAYOUTS:
            continue

        # Paths, networks and pipelines read best in a wide panel.
        context = _scene_context_text(scene)
        needs_width = any(term in context for term in _WIDE_TERMS)
        scene.layout = wide if needs_width else side[order % len(side)]

    return selected


def _scene_free_areas(product, scenes: list, indices: list[int]) -> dict:
    """Empty space (x, y, w, h) beside each given scene's text and image."""
    areas = {}

    try:
        from services.animation_renderer import find_free_area
        from services.video_renderer import (
            create_scene_layers,
            get_video_dimensions,
            scene_motion_obstacles,
        )

        size = get_video_dimensions(product.aspect_ratio, "720p")
    except Exception as error:
        print(f"Could not measure free space for animations: {error}")
        return areas

    for index in indices:
        scene = scenes[index]

        try:
            data = scene.model_dump()
            _, layers = create_scene_layers(
                data,
                size,
                product.video_style,
                None,
                product.header_font_family,
                product.header_text_size,
                product.content_font_family,
                product.content_text_size,
            )
            areas[index] = find_free_area(
                size, scene_motion_obstacles(data, size, layers, True)
            )
        except Exception as error:
            print(
                f"Could not measure free space for scene "
                f"{index + 1}: {error}"
            )

    return areas


def _filler_area(free: tuple) -> dict | None:
    """A modest drawing area centred in the empty space (None = too small)."""
    x, y, w, h = free

    if w < FILLER_MIN_FREE[0] or h < FILLER_MIN_FREE[1]:
        return None

    width = min(w * 0.92, FILLER_MAX_SIZE[0])
    height = min(h * 0.92, FILLER_MAX_SIZE[1])

    return {
        "x": round(x + (w - width) / 2, 4),
        "y": round(y + (h - height) / 2, 4),
        "width": round(width, 4),
        "height": round(height, 4),
    }


def _select_filler_scenes(
    scenes: list,
    large_indices: list[int],
    free_areas: dict,
) -> dict[int, dict]:
    """Image slides that get a small supporting illustration.

    Not every slide needs one: only about half of the eligible image slides
    are offered a filler, preferring those with something to illustrate.
    """
    candidates = []

    for index, scene in enumerate(scenes):
        if index in large_indices or scene.is_call_to_action:
            continue

        if not scene.image_filename or index not in free_areas:
            continue

        area = _filler_area(free_areas[index])

        if area is not None:
            candidates.append((index, area))

    if not candidates:
        return {}

    limit = max(1, len(candidates) // 2)
    candidates.sort(
        key=lambda item: (
            -_explanatory_score(scenes[item[0]]),
            -item[1]["width"] * item[1]["height"],
            item[0],
        )
    )

    return dict(sorted(candidates[:limit]))


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------


def _fallback_component_labels(scene, product_data: dict, allowed_words: set[str],
                               scene_words: set[str]) -> list[str]:
    """Choose two short, source-grounded feature/component labels."""
    candidates = []

    def add(value, priority=0):
        if isinstance(value, (list, tuple)):
            for item in value:
                add(item, priority)
            return
        if not isinstance(value, str):
            return
        value = re.sub(r"\s+", " ", value).strip(" .,:;|-")
        if not value:
            return
        words = _content_words(value)
        if not words or not words <= allowed_words:
            return
        if all(word in GENERIC_LABELS or word.isdigit() for word in words):
            return
        parts = value.split()
        while len(" ".join(parts)) > 32 and len(parts) > 1:
            parts.pop()
        value = " ".join(parts)
        if value and value.lower() not in {item[0].lower() for item in candidates}:
            overlap = len(_content_words(value) & scene_words)
            candidates.append((value, overlap, priority))

    # Prefer the actual feature list, then scene bullet points, then supporting
    # prose. This avoids turning generic phrases such as "better experience"
    # into pretend hardware components when the Excel/product data has features.
    add(product_data.get("features") or [], priority=0)
    add(getattr(scene, "points", []) or [], priority=1)
    add(getattr(scene, "caption", ""), priority=2)
    add(getattr(scene, "title", ""), priority=2)
    narration = str(getattr(scene, "narration", "") or "")
    add(re.split(r"[.!?;]\s+", narration), priority=3)
    add(product_data.get("description", ""), priority=4)

    candidates.sort(key=lambda item: (item[2], -item[1], len(item[0])))
    labels = []
    for label, _, _ in candidates:
        label_words = _content_words(label)
        if any(label_words & _content_words(existing) for existing in labels):
            continue
        labels.append(label)
        if len(labels) == 2:
            break

    if len(labels) < 2:
        for word in sorted(allowed_words & (scene_words or allowed_words)):
            if word in STOPWORDS or word in GENERIC_LABELS or word.isdigit():
                continue
            if any(word in _content_words(existing) for existing in labels):
                continue
            labels.append(word.capitalize())
            if len(labels) == 2:
                break

    if len(labels) < 2:
        for word in sorted(allowed_words):
            if word in STOPWORDS or word in GENERIC_LABELS or word.isdigit():
                continue
            if any(word in _content_words(existing) for existing in labels):
                continue
            labels.append(word.capitalize())
            if len(labels) == 2:
                break

    return labels[:2]


def _build_fallback_large_plan(scene, product, product_data: dict, area: dict,
                               scene_index: int, allowed_words: set[str],
                               scene_words: set[str]) -> MotionGraphicsPlan:
    """Create a deterministic product-grounded drawing if Gemini cannot."""
    labels = _fallback_component_labels(
        scene, product_data, allowed_words, scene_words
    )
    if len(labels) < 2:
        raise ValueError("Not enough source-grounded product terms for fallback drawing.")

    flip = bool(scene_index % 2)
    left_x, right_x = ((0.57, 0.04) if flip else (0.04, 0.57))
    left_label, right_label = ((labels[1], labels[0]) if flip else tuple(labels))
    static = [
        {"id": "fallback-card-a", "kind": "rounded_rect",
         "bounds": {"x": left_x, "y": 0.25, "width": 0.39, "height": 0.50},
         "fill_role": "surface", "stroke_role": "accent",
         "stroke_width": 0.004, "corner_radius": 0.025, "appear_at": 0.0},
        {"id": "fallback-card-b", "kind": "rounded_rect",
         "bounds": {"x": right_x, "y": 0.25, "width": 0.39, "height": 0.50},
         "fill_role": "surface_alt", "stroke_role": "accent",
         "stroke_width": 0.004, "corner_radius": 0.025, "appear_at": 0.15},
        {"id": "fallback-icon-a", "kind": "ellipse",
         "bounds": {"x": left_x + 0.145, "y": 0.34, "width": 0.10, "height": 0.10},
         "fill_role": "highlight", "stroke_role": "accent",
         "stroke_width": 0.003, "appear_at": 0.25},
        {"id": "fallback-icon-b", "kind": "ellipse",
         "bounds": {"x": right_x + 0.145, "y": 0.34, "width": 0.10, "height": 0.10},
         "fill_role": "highlight", "stroke_role": "accent",
         "stroke_width": 0.003, "appear_at": 0.35},
        {"id": "fallback-detail-a", "kind": "rounded_rect",
         "bounds": {"x": left_x + 0.115, "y": 0.48, "width": 0.16, "height": 0.025},
         "fill_role": "accent", "stroke_role": "accent",
         "stroke_width": 0.001, "appear_at": 0.4},
        {"id": "fallback-detail-b", "kind": "rounded_rect",
         "bounds": {"x": right_x + 0.115, "y": 0.48, "width": 0.16, "height": 0.025},
         "fill_role": "accent", "stroke_role": "accent",
         "stroke_width": 0.001, "appear_at": 0.45},
        {"id": "fallback-link", "kind": "line",
         "points": [{"x": 0.43, "y": 0.50}, {"x": 0.57, "y": 0.50}],
         "stroke_role": "muted", "stroke_width": 0.006, "appear_at": 0.5},
        {"id": "fallback-arrow", "kind": "polyline",
         "points": [{"x": 0.545, "y": 0.475}, {"x": 0.57, "y": 0.50},
                    {"x": 0.545, "y": 0.525}],
         "stroke_role": "accent", "stroke_width": 0.006, "appear_at": 0.55},
        {"id": "fallback-label-a", "kind": "text",
         "bounds": {"x": left_x + 0.025, "y": 0.59, "width": 0.34, "height": 0.09},
         "text": left_label, "stroke_role": "text", "font_size": 0.022,
         "bold": True, "align": "center", "appear_at": 0.65},
        {"id": "fallback-label-b", "kind": "text",
         "bounds": {"x": right_x + 0.025, "y": 0.59, "width": 0.34, "height": 0.09},
         "text": right_label, "stroke_role": "text", "font_size": 0.022,
         "bold": True, "align": "center", "appear_at": 0.75},
    ]

    start_x, end_x = (0.555, 0.435) if flip else (0.435, 0.555)
    frames = []
    for time_value in (0.0, 0.25, 0.5, 0.75, 1.0):
        packet_x = start_x + (end_x - start_x) * time_value
        frames.append({
            "time": time_value,
            "elements": [{
                "id": "fallback-signal", "kind": "ellipse",
                "bounds": {"x": packet_x, "y": 0.482, "width": 0.036, "height": 0.036},
                "fill_role": "highlight", "stroke_role": "accent",
                "stroke_width": 0.002, "opacity": 255,
            }],
        })

    raw = {
        "enabled": True,
        "reason": "Automatically recovered using the supplied product details.",
        "concept": {
            "subject": str(product_data.get("product_name") or getattr(scene, "title", "Product")),
            "components": [left_label, right_label],
            "action": f"{left_label} connects with {right_label}",
            "outcome": "The supplied product features are shown in a clear visual relationship.",
        },
        "static_elements": static,
        "frames": frames,
    }
    return _validate_plan_for_scene(
        raw,
        min(float(getattr(scene, "duration_seconds", 1) or 1), 30.0),
        area=area,
        mode="large",
        allowed_words=allowed_words,
        scene_words=scene_words,
    )


def _generate_scene_plan(
    scene_index: int,
    scene,
    mode: str,
    area: dict,
    product,
    product_data: dict,
    scene_context: dict,
    image_contents: list,
    attempts: int,
    used_signatures: set,
):
    """Ask Gemini for one scene's drawing, retrying with exact feedback.

    Returns (plan, last_error). plan is None when no valid drawing was
    produced; a disabled plan means Gemini declined (fillers only).
    """
    frame = FRAME_SIZES.get(getattr(product, "aspect_ratio", "16:9"), (1280, 720))
    area_px = (
        max(1, round(area["width"] * frame[0])),
        max(1, round(area["height"] * frame[1])),
    )
    context = dict(scene_context, drawing_area_pixels={
        "width": area_px[0], "height": area_px[1],
    })
    builder = _large_prompt if mode == "large" else _filler_prompt
    prompt = builder(product_data, [context], product, area_px, frame)

    allowed = _product_words(product_data) | set(_words(_scene_summary(scene)))
    scene_words = _content_words(_scene_summary(scene))
    last_error = "No valid plan was returned."

    retry_object_guidance = (
        "at least 8 distinct objects in total (at least 6 visual shapes "
        "and 2 meaningful labels for two different real components)"
        if mode == "large"
        else "at least 5 distinct objects in total (at least 3 visual shapes "
        "and 1 meaningful label)"
    )

    for attempt in range(1, attempts + 1):
        text = prompt

        if attempt > 1:
            text += f"""

RETRY {attempt} OF {attempts}. The previous drawing was rejected:
{last_error}

Fix exactly that and keep everything else that was good. Reminders: write the
concept first; draw THIS scene's own subject with recognisable parts; use
{retry_object_guidance}; use at least two distinct labels that identify two
different real components from concept.components, using only words from the
product or scene text; do not invent or force extra labels. Put everything
that stays still in static_elements; list only moving objects in the keyframes
with the same ids in every keyframe; keep
every coordinate between 0 and 1 inside the drawing area; use colour roles,
not hex values.
"""

        try:
            response = generate_content(
                [text, *image_contents],
                response_mime_type="application/json",
            )
            parsed = _parse_json_response(response)

            raw = next(
                (
                    item for item in parsed["plans"]
                    if isinstance(item, dict)
                    and item.get("scene_index") == scene_index
                ),
                None,
            ) or next(
                (item for item in parsed["plans"] if isinstance(item, dict)),
                None,
            )

            if raw is None:
                raise ValueError("The response contained no plan.")

            plan = _validate_plan_for_scene(
                {k: v for k, v in raw.items() if k != "scene_index"},
                float(scene.duration_seconds),
                area=area,
                mode=mode,
                allowed_words=allowed,
                scene_words=scene_words,
            )

            if not plan.enabled:
                if mode == "large":
                    raise ValueError(
                        "This scene must receive an enabled illustration; "
                        "draw its subject."
                    )
                return plan, ""

            signature = _plan_visual_signature(plan)

            if signature in used_signatures:
                raise ValueError(
                    "This drawing repeats another scene's composition. "
                    "Draw this scene's own subject and action."
                )

            plan = _apply_user_animation_color(plan, product)
            used_signatures.add(signature)

            print(
                f"Motion graphics ({mode}) for scene {scene_index + 1} "
                f"validated on attempt {attempt}/{attempts}."
            )

            return plan, ""

        except Exception as error:
            last_error = str(error)
            print(
                f"Motion graphics ({mode}) for scene {scene_index + 1} "
                f"attempt {attempt}/{attempts} failed: {error}"
            )

    return None, last_error


def generate_animation_plans(
    product,
    storyboard,
    available_images: list[str],
    progress_callback=None,
) -> int:
    """Generate and attach validated motion-graphic plans.

    Returns the number of scenes that received a drawing. At least two large
    illustrations are produced (an error is raised otherwise, instead of
    substituting generic decoration). Small fillers are optional extras that
    are skipped quietly when they cannot be drawn well.
    """
    scenes = storyboard.scenes

    if not scenes:
        return 0

    aspect = getattr(product, "aspect_ratio", "16:9")
    large_indices = _prepare_large_animation_scenes(scenes, aspect)

    product_data = product.model_dump(mode="json")
    product_data.pop("image_files", None)
    product_data.pop("image_urls", None)

    def context_for(index):
        scene = scenes[index]

        return {
            "scene_index": index,
            "duration_seconds": float(scene.duration_seconds),
            "title": scene.title,
            "caption": scene.caption,
            "points": scene.points,
            "narration": scene.narration,
            "is_call_to_action": scene.is_call_to_action,
        }

    def images_for(index):
        scene = scenes[index]
        image = _image_for_scene(scene.image_filename)

        if image is None:
            return []

        return [
            (
                f"Reference image for scene index {index} "
                f"({scene.image_filename}). It shows what the product looks "
                "like; use it to draw the product faithfully."
            ),
            image,
        ]

    plans = {}
    used_signatures = set()

    # 1. Large illustrations: required, one per selected explanatory scene.
    for index in large_indices:
        scene = scenes[index]
        area = PANEL_AREAS.get(scene.layout)

        if area is None:
            raise RuntimeError(
                f"Scene {index + 1} has no panel area for its illustration."
            )

        plan, error = _generate_scene_plan(
            index, scene, "large", area, product, product_data,
            context_for(index), images_for(index), GEMINI_ATTEMPTS,
            used_signatures,
        )

        if plan is None or not plan.enabled:
            # Recover locally from the supplied product/scene data instead of
            # failing the entire storyboard because Gemini's drawing failed.
            allowed = _product_words(product_data) | set(_words(_scene_summary(scene)))
            scene_words = _content_words(_scene_summary(scene))
            print(
                f"Motion graphics for scene {index + 1} did not validate "
                f"after {GEMINI_ATTEMPTS} attempts; using automatic recovery. "
                f"Last model validation issue: {error}"
            )
            plan = _build_fallback_large_plan(
                scene=scene,
                product=product,
                product_data=product_data,
                area=area,
                scene_index=index,
                allowed_words=allowed,
                scene_words=scene_words,
            )
            signature = _plan_visual_signature(plan)
            if signature in used_signatures:
                plan = _build_fallback_large_plan(
                    scene=scene,
                    product=product,
                    product_data=product_data,
                    area=area,
                    scene_index=index + len(scenes),
                    allowed_words=allowed,
                    scene_words=scene_words,
                )
                signature = _plan_visual_signature(plan)
            used_signatures.add(signature)

        plans[index] = plan
        if progress_callback:
            progress_callback(len(plans), len(large_indices))

    # 2. Small fillers beside product images: optional extras.
    candidate_indices = [
        i for i, scene in enumerate(scenes)
        if i not in large_indices and not scene.is_call_to_action
        and scene.image_filename
    ]
    free_areas = _scene_free_areas(product, scenes, candidate_indices)
    fillers = _select_filler_scenes(scenes, large_indices, free_areas)

    for index, area in fillers.items():
        try:
            plan, error = _generate_scene_plan(
                index, scenes[index], "filler", area, product, product_data,
                context_for(index), images_for(index), FILLER_ATTEMPTS,
                used_signatures,
            )
        except Exception as exc:
            plan, error = None, str(exc)

        if plan is not None and plan.enabled:
            plans[index] = plan
        else:
            print(
                f"Scene {index + 1} keeps its plain image layout "
                f"(no suitable small illustration: {error or 'declined'})."
            )

    _attach_plans(scenes, plans)

    large_count = sum(
        1 for i in large_indices
        if scenes[i].motion_graphics and scenes[i].motion_graphics.enabled
    )
    final_count = _active_scene_count(plans)

    if large_count < 2:
        raise RuntimeError(
            "Motion-graphics generation finished with "
            f"{large_count}/2 required illustrations. Refusing to continue "
            "because the video must contain at least two genuine "
            "context-specific motion graphics."
        )

    print(
        "Motion graphics:",
        f"{large_count} large illustration(s),",
        f"{final_count - large_count} small filler(s),",
        f"{len(scenes) - final_count} unchanged slide(s).",
    )

    return final_count