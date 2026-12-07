import json
import math
import re
from models.storyboard import SUPPORTED_LAYOUTS_BY_ASPECT_RATIO, Storyboard
from services.animation_generator import generate_animation_plans
from services.llm_manager import generate_content
from services.storyboard_validator import (
    MAX_SCENE_DURATION_SECONDS,
    MIN_SCENE_DURATION_SECONDS,
    scene_count_bounds,
    validate_storyboard,
)
from services.content_validator import (
    validate_storyboard_content,
    repair_overlong_narrations,
)

def build_storyboard_prompt(product, available_images: list[str], target_scene_count: int | None = None):
    product_data = product.model_dump(mode="json")
    product_data.pop("image_files", None)
    product_data.pop("image_urls", None)
    product_information = json.dumps(product_data, indent=2, ensure_ascii=False)
    image_information = json.dumps(available_images, indent=2)
    cta = str(getattr(product, "call_to_action", "") or "").strip()
    duration = float(product.video_duration_seconds)
    _, _, suggested_scene_count = scene_count_bounds(duration)
    target_scene_count = target_scene_count or suggested_scene_count
    layout_descriptions = {
        "full_screen_overlay": "full image background with a readable text overlay",
        "square_stack": "square: image above a full-width text section",
        "square_split_left": "square: image left, text right",
        "square_split_right": "square: text left, image right",
        "square_split_cards": "square: image block left with a distinct text card right",
        "landscape_split_left": "16:9: large image block left, text panel right",
        "landscape_split_right": "16:9: text panel left, large image block right",
        "landscape_image_banner": "16:9: wide image banner above a row of concise text",
        "landscape_split_cards": "16:9: image block left with a wider stacked text-card area right",
        "portrait_stack": "9:16: image above a full-width text section",
        "portrait_split_cards": "9:16: image above a separate, generous text-card section",
        "portrait_image_text_rows": "9:16: image in a left column and title/details stacked in the right column",
    }
    compatible_layouts = SUPPORTED_LAYOUTS_BY_ASPECT_RATIO[product.aspect_ratio]
    layout_instructions = "\n".join(
        f"   - {layout}: {layout_descriptions[layout]}"
        for layout in compatible_layouts
    )
    example_layout = next(
        (layout for layout in compatible_layouts if layout != "full_screen_overlay"),
        "full_screen_overlay",
    )

    prompt = f"""
You are an expert promotional video storyboard designer.

Create a complete promotional video storyboard using ONLY the supplied product information.

PRODUCT INFORMATION:
{product_information}

AVAILABLE IMAGE FILENAMES:
{image_information}

EXACT CALL TO ACTION THAT MUST END THE VIDEO:
{cta or "No call-to-action was supplied."}

VIDEO ASPECT RATIO:
{product.aspect_ratio}

REQUIREMENTS:
1. Create EXACTLY {target_scene_count} scenes for the selected {duration:g}-second duration.
   Keep each scene between {MIN_SCENE_DURATION_SECONDS:g} and {MAX_SCENE_DURATION_SECONDS:g} seconds
   where mathematically possible. Never exceed {MAX_SCENE_DURATION_SECONDS:g} seconds per scene.
   Shorter scenes are allowed only when the selected total duration makes the minimum impossible.
2. Every scene must have a meaningful title, caption, narration, layout, text_position, animation,
   image_animation, text_animation, transition, duration_seconds, image_filename, and points array.
   text_position must be exactly one of: top_left, top_right, center, bottom_left, bottom_right.
   Do not use shorthand values such as top or bottom.
3. POINTS: Every scene must have at least ONE genuine, concise supporting point. Usually 1–3 is enough;
   use more only when useful (maximum 4 on image-free slides). Do not force 2–3 points. Never invent,
   repeat, or merely rephrase the title/caption to fill the list. If a scene has little information,
   use one concise relevant product fact.
4. Choose ONLY layouts compatible with the selected aspect ratio:
{layout_instructions}
   Vary compatible layouts throughout the storyboard. Avoid repeating a layout on consecutive
   image scenes and do not use one layout for more than 40% of image scenes when alternatives exist.
   Never use a portrait stack in landscape video or a narrow side-by-side layout in portrait video.
5. IMAGES ARE OPTIONAL. Use an image only when it materially improves that scene. Some scenes should
   intentionally be image-free and use a designed background, text and visual explanation instead.
   Never reuse an image merely to fill a scene. Use only supplied filenames or null.
   If no images were supplied, set image_filename to null for every scene.
6. Do not invent specifications, certifications, prices, performance claims, or product features.
7. Keep narration concise and natural, around 2 spoken words per second or fewer.
8. The FINAL SCENE IS RESERVED FOR THE CALL TO ACTION. It must be the final message the viewer sees
   and hears. Use the exact supplied call-to-action wording in the final scene's visible title/caption
   and narration. Do not end on another feature slide after it. Mark only this final scene with
   is_call_to_action=true. Keep it uncluttered; do not add feature bullets to the CTA slide. If the CTA
   has two short sentences, split them naturally between title and caption while preserving the full wording.
9. Allocate enough time for the final CTA to be comfortably read and spoken. If necessary, take time
   from earlier scenes; do not change the selected total video duration.
10. Scene durations must add up EXACTLY to the requested video duration.
11. The legacy animation field accepts fade, zoom_in, zoom_out, slide_left,
    slide_right, pop, none. Text animations: fade, rise, slide_left, slide_right,
    pop, none. Image animations: zoom_in, zoom_out, pan_left, pan_right, pan_up,
    pan_down, none.
12. Transitions: crossfade, slide_left, slide_right, slide_up, slide_down, wipe_left,
    wipe_right, zoom. Avoid identical consecutive transitions.

Return ONLY valid JSON. No Markdown fences or explanation.

JSON shape:
{{
  "product_name": "Product name",
  "total_duration_seconds": 20,
  "scenes": [
    {{
      "duration_seconds": {duration / target_scene_count:.3f},
      "image_filename": "one supplied filename or null",
      "layout": "{example_layout}",
      "title": "Short title",
      "caption": "Short explanation",
      "points": ["One genuine supporting fact"],
      "text_position": "center",
      "animation": "none",
      "image_animation": "zoom_in",
      "text_animation": "rise",
      "transition": "crossfade",
      "narration": "Natural concise narration.",
      "is_call_to_action": false
    }}
  ]
}}
The last item in scenes MUST be the CTA scene.
"""
    return prompt


def _normalize_generated_scene_fields(storyboard_data: dict, aspect_ratio: str):
    if not isinstance(storyboard_data, dict):
        return
    scenes = storyboard_data.get("scenes")
    if not isinstance(scenes, list):
        return

    compatible_layouts = SUPPORTED_LAYOUTS_BY_ASPECT_RATIO[aspect_ratio]
    allowed_values = {
        "text_position": {"top_left", "top_right", "center", "bottom_left", "bottom_right"},
        "animation": {"fade", "zoom_in", "zoom_out", "slide_left", "slide_right", "pop", "none"},
        "image_animation": {"zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "none"},
        "text_animation": {"fade", "rise", "slide_left", "slide_right", "pop", "none"},
        "transition": {
            "crossfade", "slide_left", "slide_right", "slide_up", "slide_down",
            "wipe_left", "wipe_right", "zoom",
        },
    }
    defaults = {
        "text_position": "center",
        "animation": "fade",
        "image_animation": "none",
        "text_animation": "fade",
        "transition": "crossfade",
    }
    aliases = {
        "layout": {
            "overlay": "full_screen_overlay",
            "image_above_text": "image_top",
            "image_below_text": "image_bottom",
            "image_left": "split_left",
            "image_left_text_right": "split_left",
            "image_right": "split_right",
            "text_left_image_right": "split_right",
        },
        "text_position": {
            "top": "top_left",
            "upper": "top_left",
            "upper_left": "top_left",
            "upper_right": "top_right",
            "bottom": "bottom_left",
            "lower": "bottom_left",
            "lower_left": "bottom_left",
            "lower_right": "bottom_right",
            "top_center": "top_left",
            "bottom_center": "bottom_left",
            "middle": "center",
            "centered": "center",
        },
        "image_animation": {
            "slide_left": "pan_left",
            "slide_right": "pan_right",
            "fade": "none",
            "pop": "zoom_in",
        },
        "transition": {"fade": "crossfade", "none": "crossfade"},
    }
    repairs = []
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            continue
        layout = scene.get("layout")
        normalized_layout = (
            layout.strip().lower().replace("-", "_").replace(" ", "_")
            if isinstance(layout, str)
            else ""
        )
        normalized_layout = aliases["layout"].get(normalized_layout, normalized_layout)
        # A globally valid layout can still be invalid for the selected ratio.
        if normalized_layout not in compatible_layouts:
            replacement = next(
                (value for value in compatible_layouts if value != "full_screen_overlay"),
                "full_screen_overlay",
            )
            repairs.append(f"scene {index} layout")
            scene["layout"] = replacement
        else:
            if normalized_layout != layout:
                repairs.append(f"scene {index} layout")
            scene["layout"] = normalized_layout

        for field, allowed in allowed_values.items():
            original = scene.get(field)
            candidate = (
                original.strip().lower().replace("-", "_").replace(" ", "_")
                if isinstance(original, str)
                else ""
            )
            candidate = aliases.get(field, {}).get(candidate, candidate)
            if candidate not in allowed:
                candidate = defaults[field]
            if candidate != original:
                repairs.append(f"scene {index} {field}")
            scene[field] = candidate

    if repairs:
        print("Normalized generated storyboard enum values:", ", ".join(repairs))


def _parse_storyboard_response(response, aspect_ratio: str) -> Storyboard:
    try:
        clean_response = str(response).strip()
        clean_response = re.sub(r"^```(?:json)?\s*", "", clean_response, flags=re.IGNORECASE)
        clean_response = re.sub(r"\s*```$", "", clean_response)
        storyboard_data = json.loads(clean_response)
    except (json.JSONDecodeError, TypeError) as error:
        raise ValueError("Gemini returned invalid JSON.") from error
    _normalize_generated_scene_fields(storyboard_data, aspect_ratio)
    try:
        return Storyboard.model_validate(storyboard_data)
    except Exception as error:
        raise ValueError(f"Generated storyboard has an invalid structure: {error}") from error


def normalize_scene_durations(storyboard: Storyboard, requested_duration: float):
    """Repair scene timings so they exactly match the requested video length.

    Small and large Gemini timing discrepancies are corrected before storyboard
    validation. Existing scene pacing is preserved as far as possible: the
    missing/excess time is distributed evenly across scenes that have room,
    without crossing the configured per-scene minimum or maximum.
    """
    scenes = list(storyboard.scenes or [])
    scene_count = len(scenes)
    if not scene_count:
        raise ValueError("Storyboard contains no scenes.")

    try:
        target_seconds = float(requested_duration)
    except (TypeError, ValueError) as error:
        raise ValueError("The requested video duration is invalid.") from error

    if not math.isfinite(target_seconds) or target_seconds <= 0:
        raise ValueError("The requested video duration must be a positive number.")

    min_ms = int(round(float(MIN_SCENE_DURATION_SECONDS) * 1000))
    max_ms = int(round(float(MAX_SCENE_DURATION_SECONDS) * 1000))
    target_ms = int(round(target_seconds * 1000))

    if min_ms <= 0 or max_ms < min_ms:
        raise ValueError("The configured scene-duration limits are invalid.")

    # The final CTA has a higher minimum reading/speaking time than an ordinary
    # scene. Preserve that minimum when shortening a storyboard.
    minimums_ms = [min_ms] * scene_count
    for index, scene in enumerate(scenes):
        if getattr(scene, "is_call_to_action", False):
            cta_text = str(getattr(scene, "narration", "") or "").strip()
            cta_word_count = len(re.findall(r"\b[\w]+(?:['’-][\w]+)*\b", cta_text))
            cta_min_ms = int(round(max(4.0, cta_word_count / 2.0 + 0.5) * 1000))
            # If the requested total is tight, cap the CTA floor at the greatest
            # value that still leaves every other scene at its configured minimum.
            feasible_cta_ms = max(min_ms, target_ms - min_ms * (scene_count - 1))
            minimums_ms[index] = min(max_ms, cta_min_ms, feasible_cta_ms)

    minimum_total_ms = sum(minimums_ms)
    maximum_total_ms = scene_count * max_ms
    if not minimum_total_ms <= target_ms <= maximum_total_ms:
        raise ValueError(
            f"The generated storyboard has {scene_count} scenes, which cannot "
            f"fit the requested {target_ms / 1000:g}-second video while keeping "
            f"each scene within its duration limits. The storyboard needs a "
            "feasible scene count."
        )

    original_total = 0.0
    durations_ms = []
    default_ms = target_ms // scene_count

    for index, scene in enumerate(scenes):
        try:
            seconds = float(scene.duration_seconds)
        except (TypeError, ValueError):
            seconds = default_ms / 1000.0

        if not math.isfinite(seconds) or seconds <= 0:
            seconds = default_ms / 1000.0

        original_total += seconds
        value_ms = int(round(seconds * 1000))
        durations_ms.append(max(minimums_ms[index], min(max_ms, value_ms)))

    # Add or remove milliseconds in equal shares. Scenes that reach a limit
    # drop out of the next pass. A CTA scene cannot be shortened below its
    # speaking/reading allowance.
    difference_ms = target_ms - sum(durations_ms)
    while difference_ms != 0:
        adding_time = difference_ms > 0
        eligible = [
            index for index, value in enumerate(durations_ms)
            if (value < max_ms if adding_time else value > minimums_ms[index])
        ]
        if not eligible:
            raise ValueError(
                "The generated scene durations cannot be adjusted to the "
                "requested total without breaking the per-scene duration limits."
            )

        amount = abs(difference_ms)
        base_share, remainder = divmod(amount, len(eligible))
        if base_share == 0:
            # The remaining difference is smaller than the number of eligible
            # scenes, so one millisecond per scene is sufficient.
            for index in eligible[:remainder]:
                durations_ms[index] += 1 if adding_time else -1
            difference_ms = target_ms - sum(durations_ms)
            continue

        for position, index in enumerate(eligible):
            share = base_share + (1 if position < remainder else 0)
            if adding_time:
                applied = min(share, max_ms - durations_ms[index])
                durations_ms[index] += applied
            else:
                applied = min(share, durations_ms[index] - minimums_ms[index])
                durations_ms[index] -= applied

        difference_ms = target_ms - sum(durations_ms)

    for scene, duration_ms in zip(scenes, durations_ms):
        scene.duration_seconds = duration_ms / 1000.0

    storyboard.total_duration_seconds = target_ms / 1000.0
    corrected_total = sum(durations_ms) / 1000.0
    if abs(original_total - corrected_total) > 0.001:
        print(
            "Automatic scene-duration correction: "
            f"{original_total:.3f}s -> {corrected_total:.3f}s "
            f"(requested {target_ms / 1000:.3f}s)."
        )


def _balance_image_layouts(storyboard: Storyboard, aspect_ratio: str):
    layout_order = list(SUPPORTED_LAYOUTS_BY_ASPECT_RATIO[aspect_ratio])
    image_scenes = [scene for scene in storyboard.scenes if scene.image_filename]
    if not image_scenes:
        return

    max_per_layout = max(2, math.ceil(len(image_scenes) * 0.4))
    layout_counts = {layout: 0 for layout in layout_order}
    previous_layout = None
    for scene in image_scenes:
        layout = scene.layout if scene.layout in layout_counts else "full_screen_overlay"
        if layout == previous_layout or layout_counts[layout] >= max_per_layout:
            alternatives = [
                candidate for candidate in layout_order
                if candidate != previous_layout and layout_counts[candidate] < max_per_layout
            ]
            if alternatives:
                layout = min(alternatives, key=lambda candidate: layout_counts[candidate])
        scene.layout = layout
        layout_counts[layout] += 1
        previous_layout = layout


def _split_cta_for_display(cta: str, product_name: str) -> tuple[str, str]:
    """Split only at a real sentence boundary so the supplied CTA stays exact."""
    clean = " ".join(cta.split()).strip()
    parts = re.split(r"(?<=[.!?])\s+", clean, maxsplit=1)
    if len(parts) == 2 and len(parts[0]) <= 64:
        return parts[0], parts[1]
    # A one-sentence CTA stays intact in the caption; never split or drop punctuation.
    return "", clean or product_name


def _reserve_cta_time(storyboard: Storyboard, target_duration: float, cta: str):
    """Reserve enough CTA reading/speaking time by borrowing from earlier scenes."""
    if len(storyboard.scenes) < 2:
        return
    word_count = len(re.findall(r"\b[\w]+(?:['’-][\w]+)*\b", cta))
    # Allow a natural delivery pace plus a small reading/pause allowance.
    minimum_cta_seconds = max(4.0, word_count / 2.0 + 0.5)
    minimum_scene_seconds = min(
        MIN_SCENE_DURATION_SECONDS,
        float(target_duration) / len(storyboard.scenes),
    )
    maximum_cta_seconds = min(
        MAX_SCENE_DURATION_SECONDS,
        float(target_duration) - minimum_scene_seconds * (len(storyboard.scenes) - 1),
    )
    target = min(float(target_duration), minimum_cta_seconds, maximum_cta_seconds)
    last = storyboard.scenes[-1]
    needed = target - float(last.duration_seconds)
    if needed <= 0:
        return
    # Borrow only from scenes that can remain within the pacing limits.
    donors = sorted(storyboard.scenes[:-1], key=lambda s: float(s.duration_seconds), reverse=True)
    for donor in donors:
        available = max(0.0, float(donor.duration_seconds) - minimum_scene_seconds)
        take = min(available, needed)
        if take > 0:
            donor.duration_seconds = round(float(donor.duration_seconds) - take, 3)
            last.duration_seconds = round(float(last.duration_seconds) + take, 3)
            needed = round(needed - take, 3)
        if needed <= 0.001:
            break
    # Rebase the CTA from the final sum so rounding cannot change the exact timeline.
    earlier_total = sum(float(scene.duration_seconds) for scene in storyboard.scenes[:-1])
    last.duration_seconds = round(float(target_duration) - earlier_total, 3)
    if last.duration_seconds <= 0:
        return
    storyboard.total_duration_seconds = float(target_duration)


def _enforce_final_cta(storyboard: Storyboard, product, available_images: list[str]):
    cta = str(getattr(product, "call_to_action", "") or "").strip()
    if not storyboard.scenes:
        return
    if not cta:
        for scene in storyboard.scenes:
            scene.is_call_to_action = False
        return
    product_name = str(getattr(product, "product_name", "") or storyboard.product_name)
    final_scene = storyboard.scenes[-1]
    storyboard_duration = float(storyboard.total_duration_seconds)
    _reserve_cta_time(storyboard, storyboard_duration, cta)
    title, caption = _split_cta_for_display(cta, product_name)
    if title:
        final_scene.title = title
        final_scene.caption = caption
    else:
        final_scene.title = caption
        final_scene.caption = ""
    # Keep at least one genuine, non-empty point as required by the project rules.
    points = [str(p).strip() for p in (final_scene.points or []) if p and str(p).strip()]
    if not points:
        points = [product_name]
    final_scene.points = points[:(4 if not final_scene.image_filename else 3)]
    final_scene.narration = cta
    for scene in storyboard.scenes:
        scene.is_call_to_action = False
    final_scene.is_call_to_action = True
    # If Gemini left the CTA scene without an image, that is an intentional designed slide.
    # Otherwise retain its chosen/reused image; do not change other scenes' image assignments.


def generate_scenes(product, available_images: list[str], progress_callback=None):
    def report(percent, stage):
        if progress_callback:
            progress_callback(percent, stage)

    report(8, "Preparing storyboard")
    requested_duration = float(product.video_duration_seconds)
    minimum_count, maximum_count, target_count = scene_count_bounds(requested_duration)
    prompt = build_storyboard_prompt(product, available_images, target_count)
    storyboard = None
    for attempt in range(3):
        report(12 + attempt * 8, f"Generating storyboard (attempt {attempt + 1}/3)")
        response = generate_content(prompt, response_mime_type="application/json")
        storyboard = _parse_storyboard_response(response, product.aspect_ratio)
        if minimum_count <= len(storyboard.scenes) <= maximum_count:
            break
        if attempt < 2:
            prompt = (
                f"{prompt}\n\nThe previous response contained {len(storyboard.scenes)} scenes. "
                f"Regenerate the complete JSON with exactly {target_count} scenes. "
                f"The valid scene count range is {minimum_count} to {maximum_count}."
            )
    if storyboard is None or not minimum_count <= len(storyboard.scenes) <= maximum_count:
        actual_count = len(storyboard.scenes) if storyboard else 0
        raise ValueError(
            f"Unable to generate a storyboard with the required scene pacing "
            f"({minimum_count}-{maximum_count} scenes for {requested_duration:g} seconds); "
            f"the generated storyboard had {actual_count} scenes."
        )

    report(42, "Checking storyboard structure and scene timing")

    # Normalize Gemini's scene timings BEFORE validation. Otherwise a valid
    # storyboard with a small total-duration discrepancy (for example 116s
    # instead of 120s) is rejected before the automatic repair can run.
    normalize_scene_durations(storyboard, requested_duration)
    validate_storyboard(
        storyboard=storyboard,
        requested_duration=product.video_duration_seconds,
        available_images=available_images,
    )

    if product.voiceover:
        report(54, "Checking narration")
        repair_report = repair_overlong_narrations(
            storyboard=storyboard,
            product=product,
            generate_content_fn=generate_content,
            max_attempts=2,
        )
        if repair_report.get("repaired_scene_count", 0) > 0:
            print("Automatic narration repair:", repair_report)

    report(64, "Validating product details and scene content")

    # Apply the exact CTA AFTER narration repair so it cannot be overwritten by a rewrite.
    _enforce_final_cta(storyboard, product, available_images)
    normalize_scene_durations(storyboard, requested_duration)
    _balance_image_layouts(storyboard, product.aspect_ratio)
    validate_storyboard(
        storyboard=storyboard,
        requested_duration=product.video_duration_seconds,
        available_images=available_images,
        enforce_scene_pacing=True,
        expected_aspect_ratio=product.aspect_ratio,
    )

    content_report = validate_storyboard_content(
        storyboard,
        product,
        voiceover_enabled=bool(product.voiceover),
    )
    print("Storyboard content/timing preflight:", content_report)

    transition_choices = [
        "crossfade", "slide_left", "wipe_right", "zoom",
        "slide_up", "wipe_left", "slide_right", "slide_down",
    ]
    previous_transition = None
    for index, scene_item in enumerate(storyboard.scenes):
        current_transition = scene_item.transition
        if index > 0 and current_transition == previous_transition:
            alternatives = [value for value in transition_choices if value != previous_transition]
            current_transition = alternatives[(index - 1) % len(alternatives)]
            scene_item.transition = current_transition
        previous_transition = current_transition

    # Every video must contain at least two context-specific frame-by-frame
    # motion graphics. Only those two selected explanatory scenes are required;
    # the remaining scenes may stay image-led, text-led, or animation-free.
    report(72, "Preparing scene animations")

    def animation_progress(completed, total):
        percent = 74 + round(24 * completed / max(1, total))
        report(percent, f"Creating scene animations ({completed}/{total})")

    active_animation_scenes = generate_animation_plans(
        product,
        storyboard,
        available_images,
        progress_callback=animation_progress,
    )
    report(100, "Storyboard ready for review")

    print(
        f"Frame-by-frame motion graphics: "
        f"{active_animation_scenes}/{len(storyboard.scenes)} scenes "
        "(minimum required: 2). Other scenes keep their normal image/text layout."
    )

    return storyboard.model_dump()
