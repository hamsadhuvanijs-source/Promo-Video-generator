"""Background-aware renderer for AI-generated motion graphics."""

import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont


SEMANTIC_TYPES = {
    "network_topology",
    "sound_wave",
    "data_flow",
    "process_flow",
    "metric_gauge",
    "radial_diagram",
    "timeline",
    "animated_chart",
    "comparison_visual",
    "interface_mockup",
    "exploded_product_view",
}


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, float(value)))


def _xy(point, size):
    return (
        int(round(float(point["x"]) * size[0])),
        int(round(float(point["y"]) * size[1])),
    )


def _ease(t, kind):
    t = _clamp(t)

    if kind == "ease_in":
        return t * t
    if kind == "ease_out":
        return 1 - (1 - t) ** 2
    if kind == "ease_in_out":
        return 3 * t * t - 2 * t * t * t

    return t


def _keyframe_state(element, progress):
    frames = element.get("keyframes") or []

    if not frames:
        return {
            "x": None,
            "y": None,
            "scale": 1.0,
            "rotation": 0.0,
            "opacity": element.get("opacity", 220),
        }

    frames = sorted(frames, key=lambda item: float(item.get("time", 0)))

    if progress <= float(frames[0].get("time", 0)):
        a = b = frames[0]
        amount = 0.0

    elif progress >= float(frames[-1].get("time", 1)):
        a = b = frames[-1]
        amount = 0.0

    else:
        a, b = frames[0], frames[-1]

        for left, right in zip(frames, frames[1:]):
            if float(left["time"]) <= progress <= float(right["time"]):
                a, b = left, right
                break

        span = max(0.000001, float(b["time"]) - float(a["time"]))

        amount = _ease(
            (progress - float(a["time"])) / span,
            b.get("easing", "ease_in_out"),
        )

    result = {}

    for key, default in (
        ("x", None),
        ("y", None),
        ("scale", 1.0),
        ("rotation", 0.0),
        ("opacity", element.get("opacity", 220)),
    ):
        first = a.get(key, default)
        second = b.get(key, default)

        if first is None and second is None:
            result[key] = None
        else:
            first = default if first is None else float(first)
            second = default if second is None else float(second)

            result[key] = first + (second - first) * amount

    return result


def _partial_path(points, progress):
    if len(points) < 2:
        return points

    lengths = [
        math.dist(points[index], points[index + 1])
        for index in range(len(points) - 1)
    ]

    total = sum(lengths)

    if total <= 0:
        return points[:1]

    remaining = total * _clamp(progress)
    result = [points[0]]

    for start, end, length in zip(points, points[1:], lengths):
        if remaining >= length:
            result.append(end)
            remaining -= length

        elif remaining > 0 and length > 0:
            ratio = remaining / length

            result.append((
                start[0] + (end[0] - start[0]) * ratio,
                start[1] + (end[1] - start[1]) * ratio,
            ))
            break

        else:
            break

    return result


def _luminance(rgb):
    values = []

    for channel in rgb:
        value = channel / 255.0

        if value <= 0.04045:
            value /= 12.92
        else:
            value = ((value + 0.055) / 1.055) ** 2.4

        values.append(value)

    return (
        0.2126 * values[0]
        + 0.7152 * values[1]
        + 0.0722 * values[2]
    )


def _contrast_ratio(first, second):
    a = _luminance(first)
    b = _luminance(second)

    lighter = max(a, b)
    darker = min(a, b)

    return (lighter + 0.05) / (darker + 0.05)


def _parse_color(value):
    if not isinstance(value, str):
        return None

    value = value.strip().lstrip("#")

    if len(value) != 6:
        return None

    try:
        return tuple(
            int(value[index:index + 2], 16)
            for index in (0, 2, 4)
        )
    except ValueError:
        return None


def _sample_background(background, point, radius):
    if background is None:
        return (40, 40, 40)

    x, y = point
    width, height = background.size

    left = max(0, x - radius)
    top = max(0, y - radius)
    right = min(width, x + radius + 1)
    bottom = min(height, y + radius + 1)

    if right <= left or bottom <= top:
        return (40, 40, 40)

    crop = background.convert("RGB").crop(
        (left, top, right, bottom)
    )

    pixels = np.asarray(crop, dtype=np.float32)

    if pixels.size == 0:
        return (40, 40, 40)

    return tuple(
        int(value)
        for value in np.mean(pixels, axis=(0, 1))
    )


def _resolve_color(background, anchor, short_edge, palette_accent=None):
    sample = _sample_background(
        background,
        anchor,
        max(8, int(short_edge * 0.025)),
    )

    candidates = []

    if palette_accent is not None:
        candidates.append(tuple(palette_accent))

    candidates.extend([
        (255, 255, 255),
        (20, 22, 28),
        (0, 225, 210),
        (255, 110, 80),
        (100, 190, 255),
        (255, 100, 190),
        (170, 245, 130),
        (245, 190, 80),
    ])

    # Prefer the supplied palette accent when it is clearly visible.
    for candidate in candidates:
        if _contrast_ratio(candidate, sample) >= 3.0:
            return candidate

    # Otherwise select the colour with the strongest contrast.
    return max(
        candidates,
        key=lambda candidate: _contrast_ratio(candidate, sample),
    )


def _draw_component(
    draw,
    kind,
    box,
    color,
    stroke,
    progress,
    config,
    opacity,
):
    x1, y1, x2, y2 = box

    x1, x2 = sorted((int(x1), int(x2)))
    y1, y2 = sorted((int(y1), int(y2)))

    width = max(2, x2 - x1)
    height = max(2, y2 - y1)

    cx = (x1 + x2) // 2
    cy = (y1 + y2) // 2

    progress = _clamp(progress)

    fill = (*color[:3], max(35, int(opacity * 0.16)))

    if kind == "network_topology":
        nodes = config.get("nodes", 5)

        if isinstance(nodes, int):
            count = max(3, min(8, nodes))
            nodes = [
                [
                    0.5 + 0.36 * math.cos(
                        -math.pi / 2 + 2 * math.pi * index / count
                    ),
                    0.5 + 0.36 * math.sin(
                        -math.pi / 2 + 2 * math.pi * index / count
                    ),
                ]
                for index in range(count)
            ]

        if not isinstance(nodes, list):
            nodes = [[0.18, 0.5], [0.5, 0.18], [0.82, 0.5], [0.5, 0.82]]

        points = [
            (
                int(x1 + _clamp(point[0]) * width),
                int(y1 + _clamp(point[1]) * height),
            )
            for point in nodes[:8]
            if isinstance(point, (list, tuple)) and len(point) == 2
        ]

        for index, point in enumerate(points[1:]):
            if progress >= (index + 1) / max(1, len(points) - 1):
                draw.line(
                    (points[0], point),
                    fill=color,
                    width=stroke,
                )

        for index, point in enumerate(points):
            if progress >= index / max(1, len(points)):
                radius = max(5, stroke * 3)

                draw.ellipse(
                    (
                        point[0] - radius,
                        point[1] - radius,
                        point[0] + radius,
                        point[1] + radius,
                    ),
                    fill=color,
                )

    elif kind == "sound_wave":
        bars = max(9, min(31, int(config.get("bars", 19))))
        gap = width / bars
        bar_width = max(2, int(gap * 0.62))

        for index in range(bars):
            if progress < index / bars:
                continue

            envelope = 0.25 + 0.75 * abs(
                math.sin(index / max(1, bars - 1) * math.pi)
            )

            pulse = 0.60 + 0.40 * abs(
                math.sin(progress * math.pi * 2 + index * 0.48)
            )

            bar_height = max(
                3,
                int(height * 0.43 * envelope * pulse),
            )

            x = int(x1 + index * gap)

            draw.rounded_rectangle(
                (
                    x,
                    cy - bar_height,
                    x + bar_width,
                    cy + bar_height,
                ),
                radius=max(1, bar_width // 2),
                fill=color,
            )

    elif kind in {"data_flow", "process_flow"}:
        count = max(3, min(6, int(config.get("steps", 4))))

        centers = [
            (int(x1 + (index + 0.5) * width / count), cy)
            for index in range(count)
        ]

        radius = max(7, min(18, int(min(width / count, height) * 0.20)))

        for index, point in enumerate(centers):
            if index > 0 and progress >= index / count:
                previous = centers[index - 1]

                draw.line(
                    (
                        previous[0] + radius,
                        cy,
                        point[0] - radius,
                        cy,
                    ),
                    fill=color,
                    width=stroke,
                )

            if progress >= index / count:
                draw.ellipse(
                    (
                        point[0] - radius,
                        point[1] - radius,
                        point[0] + radius,
                        point[1] + radius,
                    ),
                    fill=fill,
                    outline=color,
                    width=stroke,
                )

    elif kind == "metric_gauge":
        start_angle = 200
        end_angle = 340

        radius = int(min(width, height) * 0.42)

        draw.arc(
            (
                cx - radius,
                cy - radius,
                cx + radius,
                cy + radius,
            ),
            start=start_angle,
            end=end_angle,
            fill=(*color[:3], 90),
            width=max(stroke * 2, 4),
        )

        current_angle = start_angle + (end_angle - start_angle) * progress

        draw.arc(
            (
                cx - radius,
                cy - radius,
                cx + radius,
                cy + radius,
            ),
            start=start_angle,
            end=current_angle,
            fill=color,
            width=max(stroke * 3, 6),
        )

    elif kind == "radial_diagram":
        count = max(3, min(8, int(config.get("nodes", 5))))
        radius = int(min(width, height) * 0.34)

        draw.ellipse(
            (
                cx - radius,
                cy - radius,
                cx + radius,
                cy + radius,
            ),
            outline=(*color[:3], 100),
            width=stroke,
        )

        for index in range(count):
            if progress < index / count:
                continue

            angle = -math.pi / 2 + 2 * math.pi * index / count

            px = cx + int(radius * math.cos(angle))
            py = cy + int(radius * math.sin(angle))

            draw.line((cx, cy, px, py), fill=color, width=stroke)

            node_radius = max(5, stroke * 3)

            draw.ellipse(
                (
                    px - node_radius,
                    py - node_radius,
                    px + node_radius,
                    py + node_radius,
                ),
                fill=color,
            )

    elif kind == "timeline":
        count = max(3, min(7, int(config.get("milestones", 5))))

        draw.line(
            (x1, cy, x2, cy),
            fill=(*color[:3], 100),
            width=stroke,
        )

        for index in range(count):
            if progress < index / count:
                continue

            px = int(x1 + index * width / (count - 1))
            radius = max(5, stroke * 3)

            draw.ellipse(
                (
                    px - radius,
                    cy - radius,
                    px + radius,
                    cy + radius,
                ),
                fill=color,
            )

    elif kind == "animated_chart":
        values = config.get("values")

        # Never fabricate chart values.
        if not isinstance(values, list) or not values:
            return

        values = [
            _clamp(value)
            for value in values[:10]
            if isinstance(value, (int, float))
        ]

        if len(values) < 2:
            return

        points = [
            (
                int(x1 + index * width / (len(values) - 1)),
                int(y2 - value * height),
            )
            for index, value in enumerate(values)
        ]

        visible = _partial_path(points, progress)

        if len(visible) >= 2:
            draw.line(
                visible,
                fill=color,
                width=max(stroke * 2, 3),
                joint="curve",
            )

    elif kind == "comparison_visual":
        mid = cx
        draw.line((mid, y1, mid, y2), fill=color, width=stroke)

        bar_height = int(height * 0.65 * progress)

        draw.rounded_rectangle(
            (
                x1 + width * 0.18,
                cy - bar_height // 2,
                x1 + width * 0.38,
                cy + bar_height // 2,
            ),
            radius=5,
            fill=color,
        )

        draw.rounded_rectangle(
            (
                x1 + width * 0.62,
                cy - int(height * 0.48),
                x1 + width * 0.82,
                cy + int(height * 0.48),
            ),
            radius=5,
            outline=color,
            width=stroke,
        )

    elif kind == "interface_mockup":
        draw.rounded_rectangle(
            box,
            radius=max(5, stroke * 2),
            outline=color,
            width=stroke,
        )

        draw.line(
            (x1, y1 + height * 0.18, x2, y1 + height * 0.18),
            fill=color,
            width=stroke,
        )

        for index in range(3):
            px = int(x1 + width * (0.06 + index * 0.07))
            radius = max(2, stroke)

            draw.ellipse(
                (
                    px - radius,
                    y1 + height * 0.09 - radius,
                    px + radius,
                    y1 + height * 0.09 + radius,
                ),
                fill=color,
            )

        for index in range(3):
            y = int(y1 + height * (0.36 + index * 0.20))

            draw.rounded_rectangle(
                (
                    x1 + width * 0.10,
                    y,
                    x1 + width * (0.10 + 0.55 * progress),
                    y + max(3, stroke * 2),
                ),
                radius=2,
                fill=color,
            )

    elif kind == "exploded_product_view":
        for index in range(3):
            y = int(y1 + height * (0.18 + index * 0.32))
            offset = int((1 - progress) * height * 0.12)
            box_width = int(width * (0.38 - index * 0.04))

            draw.rounded_rectangle(
                (
                    cx - box_width // 2,
                    y - offset,
                    cx + box_width // 2,
                    y + height * 0.14 - offset,
                ),
                radius=8,
                outline=color,
                width=stroke,
            )



# ---------------------------------------------------------------------------
# LLM-authored vector drawings
#
# The LLM draws complete frames (keyframes) of an illustration. This section
# turns them into smooth video: it interpolates every object between the
# keyframes, anti-aliases the result, adapts colours to the real background
# and keeps everything inside the area that is genuinely free on the slide.
# ---------------------------------------------------------------------------

# Anti-aliasing: drawings are rasterised at 2x and scaled down.
SUPERSAMPLE = 2

# The keyframes play over this share of the scene; the finished drawing is
# then held so the viewer can read the outcome before the scene ends.
BUILD_FRACTION = 0.80

# Smallest free area (fraction of the frame) in which a drawing may be shown.
MIN_MOTION_FREE = 0.08

_DRAWING_FONT_PATHS = {
    False: (
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ),
    True: (
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ),
}

_ROLE_NAMES = ("accent", "highlight", "surface", "surface_alt", "text", "muted")


@lru_cache(maxsize=96)
def _drawing_font(size: int, bold: bool = False):
    for path in _DRAWING_FONT_PATHS[bool(bold)]:
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), max(8, int(size)))
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=max(8, int(size)))
    except TypeError:
        return ImageFont.load_default()


def _mix(first, second, amount):
    amount = _clamp(amount)
    return tuple(
        int(round(first[i] + (second[i] - first[i]) * amount))
        for i in range(3)
    )


def _ensure_contrast(color, background, minimum):
    """Nudge a colour toward white/black until it reads on the background.

    The hue is kept as far as possible, so a designed palette survives
    instead of being replaced by one fixed colour.
    """
    color = tuple(int(v) for v in color[:3])

    if _contrast_ratio(color, background) >= minimum:
        return color

    light, dark = (255, 255, 255), (15, 18, 24)
    target = (
        light
        if _contrast_ratio(light, background) >= _contrast_ratio(dark, background)
        else dark
    )

    for step in range(1, 11):
        candidate = _mix(color, target, step / 10)

        if _contrast_ratio(candidate, background) >= minimum:
            return candidate

    return target


def _build_palette(background_rgb, theme_accent=None, user_accent=None):
    """Colour roles chosen for the real background behind the drawing."""
    background_rgb = tuple(int(v) for v in background_rgb[:3])
    light, dark = (255, 255, 255), (15, 18, 24)
    on_dark = (
        _contrast_ratio(light, background_rgb)
        >= _contrast_ratio(dark, background_rgb)
    )
    ink = light if on_dark else dark

    base_accent = (
        _parse_color(user_accent)
        or (tuple(theme_accent) if theme_accent is not None else None)
        or (0, 200, 190)
    )
    accent = _ensure_contrast(base_accent, background_rgb, 3.0)

    highlight = None

    for candidate in (
        (255, 196, 64), (255, 120, 90), (110, 215, 255),
        (150, 240, 130), (255, 120, 200),
    ):
        far_from_accent = sum(
            abs(candidate[i] - accent[i]) for i in range(3)
        ) >= 150

        if far_from_accent and _contrast_ratio(candidate, background_rgb) >= 3.0:
            highlight = candidate
            break

    if highlight is None:
        highlight = _ensure_contrast(
            _mix(accent, ink, 0.55), background_rgb, 3.0
        )

    return {
        "accent": accent,
        "highlight": highlight,
        "surface": _mix(_mix(background_rgb, accent, 0.18), ink, 0.05),
        "surface_alt": _mix(background_rgb, accent, 0.34),
        "text": ink,
        "muted": _mix(ink, background_rgb, 0.42),
    }


def _pchip_slopes(times, values):
    """Slopes for a monotone cubic curve: smooth velocity, no overshoot."""
    count = len(values)
    deltas = [
        (values[i + 1] - values[i]) / max(1e-9, times[i + 1] - times[i])
        for i in range(count - 1)
    ]
    slopes = [0.0] * count

    for i in range(1, count - 1):
        if deltas[i - 1] * deltas[i] > 0:
            slopes[i] = (
                2 * deltas[i - 1] * deltas[i] / (deltas[i - 1] + deltas[i])
            )

    # Zero slope at both ends: the whole animation eases in and settles.
    return slopes


def _series_value(times, values, segment, amount):
    """Value of a numeric property inside one segment of the timeline."""
    v0, v1 = float(values[segment]), float(values[segment + 1])

    if v0 == v1:
        return v0

    slopes = _pchip_slopes(times, [float(v) for v in values])
    h = times[segment + 1] - times[segment]
    t2, t3 = amount * amount, amount ** 3

    return (
        (2 * t3 - 3 * t2 + 1) * v0
        + (t3 - 2 * t2 + amount) * h * slopes[segment]
        + (-2 * t3 + 3 * t2) * v1
        + (t3 - t2) * h * slopes[segment + 1]
    )


def _frame_tracks(frames):
    """Group the keyframes' objects by stable ID.

    An object missing from a keyframe is carried over from its nearest
    keyframe at zero opacity, so it can still fade/move in and out smoothly.
    """
    times = [float(frame["time"]) for frame in frames]
    order, tracks = [], {}

    for frame in frames:
        for element in frame["elements"]:
            if element["id"] not in tracks:
                order.append(element["id"])
                tracks[element["id"]] = [None] * len(frames)

    for index, frame in enumerate(frames):
        for element in frame["elements"]:
            tracks[element["id"]][index] = element

    for element_id in order:
        track = tracks[element_id]
        last = None

        for index in range(len(track)):
            if track[index] is None:
                track[index] = None if last is None else dict(last, opacity=0)
            else:
                last = track[index]

        last = None

        for index in range(len(track) - 1, -1, -1):
            if track[index] is None:
                track[index] = dict(last, opacity=0)
            else:
                last = track[index]

    return times, order, tracks


def _evaluate_track(times, track, segment, amount):
    """One object's state at a point inside a timeline segment."""
    first, second = track[segment], track[segment + 1]
    smooth = amount * amount * (3 - 2 * amount)
    item = dict(second if amount >= 0.5 else first)

    def number(getter, default):
        return [
            float(getter(element) if getter(element) is not None else default)
            for element in track
        ]

    def blend(getter, default):
        return _series_value(times, number(getter, default), segment, amount)

    if first.get("bounds") and second.get("bounds"):
        item["bounds"] = {
            key: blend(lambda e, k=key: (e.get("bounds") or {}).get(k), 0)
            for key in ("x", "y", "width", "height")
        }

    first_points = first.get("points") or []
    second_points = second.get("points") or []

    if (
        first_points
        and len(first_points) == len(second_points)
        and all(len(e.get("points") or []) == len(first_points) for e in track)
    ):
        item["points"] = [
            {
                axis: blend(
                    lambda e, i=i, a=axis: (e["points"][i])[a], 0)
                for axis in ("x", "y")
            }
            for i in range(len(first_points))
        ]

    for key, default in (
        ("opacity", 255), ("stroke_width", 0.0025), ("font_size", 0.022),
        ("start_angle", 200), ("end_angle", 340), ("corner_radius", 0.008),
    ):
        item[key] = blend(lambda e, k=key: e.get(k), default)

    item["opacity"] = _clamp(item["opacity"], 0, 255)
    item["_colors"] = {
        "stroke": (_color_spec(first, "stroke"), _color_spec(second, "stroke")),
        "fill": (_color_spec(first, "fill"), _color_spec(second, "fill")),
        "amount": smooth,
    }

    if first.get("text") != second.get("text"):
        item["_texts"] = [
            (first.get("text", ""), 1 - smooth),
            (second.get("text", ""), smooth),
        ]
    else:
        item["_texts"] = [(second.get("text", ""), 1.0)]

    return item


def _color_spec(element, which):
    role = element.get(f"{which}_role")

    if role in _ROLE_NAMES:
        return ("role", role)

    value = _parse_color(element.get(which))

    return ("hex", value) if value is not None else None


class _Painter:
    """Draws smooth, anti-aliased vector objects onto one region."""

    def __init__(
        self, video_size, region, palette, background_rgb, scene_alpha,
        font_getter=None,
    ):
        self.width, self.height = video_size
        self.short_edge = min(self.width, self.height)
        self.src_x, self.src_y = region["src"][0], region["src"][1]
        self.scale = region["scale"]
        self.ss = SUPERSAMPLE
        size = (
            max(2, int(round(region["dst"][2] * self.ss))),
            max(2, int(round(region["dst"][3] * self.ss))),
        )
        self.canvas = Image.new("RGBA", size, (0, 0, 0, 0))
        self.palette = palette
        self.background_rgb = background_rgb
        self.scene_alpha = scene_alpha
        self.font_getter = font_getter
        self.fills = []
        self.measure = ImageDraw.Draw(Image.new("L", (4, 4)))

    # --- geometry -------------------------------------------------------
    def point(self, nx, ny):
        return (
            (float(nx) * self.width - self.src_x) * self.scale * self.ss,
            (float(ny) * self.height - self.src_y) * self.scale * self.ss,
        )

    def length(self, fraction):
        return float(fraction) * self.short_edge * self.scale * self.ss

    def box(self, bounds):
        x1, y1 = self.point(bounds["x"], bounds["y"])
        x2, y2 = self.point(
            bounds["x"] + bounds["width"], bounds["y"] + bounds["height"]
        )
        return x1, y1, x2, y2

    # --- colour ---------------------------------------------------------
    def _resolve(self, spec, under, minimum, default_role):
        if spec is None:
            rgb = self.palette[default_role] if default_role else None
        elif spec[0] == "role":
            rgb = self.palette[spec[1]]
        else:
            rgb = spec[1]

        if rgb is None:
            return None

        return _ensure_contrast(rgb, under, minimum) if minimum else tuple(rgb)

    def color(self, pair, amount, under, minimum, default_role):
        first = self._resolve(pair[0], under, minimum, default_role)
        second = self._resolve(pair[1], under, minimum, default_role)

        if first is None or second is None:
            return second if first is None else first

        return _mix(first, second, amount)

    def under_color(self, x, y):
        """Colour a label is actually drawn over (a card or the slide)."""
        for box, rgb, alpha in reversed(self.fills):
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                return _mix(self.background_rgb, rgb, alpha / 255.0)

        return self.background_rgb

    # --- drawing --------------------------------------------------------
    def paint(self, item):
        opacity = _clamp(item["opacity"], 0, 255) * self.scene_alpha

        if opacity < 1.0:
            return

        alpha = int(round(opacity))
        kind = item["kind"]
        colors = item["_colors"]
        amount = colors["amount"]
        stroke_width = max(
            1, int(round(self.length(item.get("stroke_width", 0.0025))))
        )

        if kind == "text":
            self._paint_text(item, opacity)
            return

        bounds = item.get("bounds")
        points = [
            self.point(p["x"], p["y"]) for p in (item.get("points") or [])
        ]

        fill = self.color(colors["fill"], amount, self.background_rgb, 0, None)
        stroke = self.color(
            colors["stroke"], amount, self.background_rgb, 2.2, "accent"
        )

        if kind in {"line", "polyline", "arrow", "polygon"}:
            if not points:
                return
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            pad = stroke_width * 4 + 6
            area = (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)
        elif bounds:
            x1, y1, x2, y2 = self.box(bounds)
            pad = stroke_width + 2
            area = (min(x1, x2) - pad, min(y1, y2) - pad,
                    max(x1, x2) + pad, max(y1, y2) + pad)
        else:
            return

        layer, origin = self._layer(area)

        if layer is None:
            return

        ox, oy = origin
        draw = ImageDraw.Draw(layer)
        stroke_rgba = (*stroke, alpha) if stroke else None
        fill_rgba = (*fill, alpha) if fill else None

        def shifted(values):
            return [(x - ox, y - oy) for x, y in values]

        if kind in {"line", "polyline", "arrow"}:
            line = shifted(points)
            draw.line(line, fill=stroke_rgba, width=stroke_width, joint="curve")

            if stroke_width >= 3:
                cap = stroke_width / 2
                for cx, cy in (line[0], line[-1]):
                    draw.ellipse((cx - cap, cy - cap, cx + cap, cy + cap),
                                 fill=stroke_rgba)

            if kind == "arrow":
                (xa, ya), (xb, yb) = line[-2], line[-1]
                direction = math.atan2(yb - ya, xb - xa)
                head = max(stroke_width * 3.6, self.length(0.012))
                draw.polygon([
                    (xb, yb),
                    (xb - head * math.cos(direction - 0.5),
                     yb - head * math.sin(direction - 0.5)),
                    (xb - head * math.cos(direction + 0.5),
                     yb - head * math.sin(direction + 0.5)),
                ], fill=stroke_rgba)

        elif kind == "polygon":
            corners = shifted(points)
            if len(corners) >= 3:
                draw.polygon(corners, fill=fill_rgba)
                if stroke_rgba and stroke_width >= 1:
                    draw.line(corners + [corners[0]], fill=stroke_rgba,
                              width=stroke_width, joint="curve")

        else:
            x1, y1, x2, y2 = self.box(bounds)
            rect = (min(x1, x2) - ox, min(y1, y2) - oy,
                    max(x1, x2) - ox, max(y1, y2) - oy)

            if kind == "rect":
                draw.rectangle(rect, fill=fill_rgba, outline=stroke_rgba,
                               width=stroke_width)
            elif kind == "rounded_rect":
                radius = max(1, self.length(item.get("corner_radius", 0.008)))
                radius = min(radius, (rect[2] - rect[0]) / 2,
                             (rect[3] - rect[1]) / 2)
                draw.rounded_rectangle(rect, radius=radius, fill=fill_rgba,
                                       outline=stroke_rgba, width=stroke_width)
            elif kind == "ellipse":
                draw.ellipse(rect, fill=fill_rgba, outline=stroke_rgba,
                             width=stroke_width)
            elif kind == "arc":
                start = float(item.get("start_angle", 200))
                end = float(item.get("end_angle", 340))
                if fill_rgba:
                    draw.pieslice(rect, start=start, end=end, fill=fill_rgba)
                draw.arc(rect, start=start, end=end, fill=stroke_rgba,
                         width=max(2, stroke_width))

            if fill_rgba and kind in {"rect", "rounded_rect", "ellipse"}:
                self.fills.append((
                    (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)),
                    fill, alpha,
                ))

        self._composite(layer, origin)

    def _layer(self, area):
        left = int(math.floor(max(0, area[0])))
        top = int(math.floor(max(0, area[1])))
        right = int(math.ceil(min(self.canvas.width, area[2])))
        bottom = int(math.ceil(min(self.canvas.height, area[3])))

        if right <= left or bottom <= top:
            return None, (0, 0)

        return Image.new("RGBA", (right - left, bottom - top), (0, 0, 0, 0)), (left, top)

    def _composite(self, layer, origin):
        self.canvas.alpha_composite(layer, origin)

    def _font(self, size, bold):
        if self.font_getter is not None:
            try:
                return self.font_getter(int(size), bool(bold))
            except Exception:
                pass

        return _drawing_font(int(size), bool(bold))

    def _paint_text(self, item, opacity):
        bounds = item.get("bounds")

        if not bounds:
            return

        x1, y1, x2, y2 = self.box(bounds)
        x1, x2 = sorted((x1, x2))
        y1, y2 = sorted((y1, y2))
        box_w, box_h = max(4, x2 - x1), max(4, y2 - y1)
        layer, origin = self._layer((x1, y1, x2, y2))

        if layer is None:
            return

        colors = item["_colors"]
        under = self.under_color((x1 + x2) / 2, (y1 + y2) / 2)
        rgb = self.color(colors["stroke"], colors["amount"], under, 4.5, "text")
        bold = bool(item.get("bold", False))
        align = item.get("align", "center")
        minimum = max(8, int(self.length(0.010)))

        for text, weight in item["_texts"]:
            text = str(text or "")
            weight_alpha = int(round(opacity * weight))

            if not text.strip() or weight_alpha < 2:
                continue

            size = max(minimum, int(self.length(item.get("font_size", 0.022))))

            # shrink until the whole label fits inside its own box
            while True:
                font = self._font(size, bold)
                lines = []
                for raw in text.splitlines() or [text]:
                    lines.extend(_wrap_drawing_text(
                        self.measure, raw, font, box_w))

                heights = [
                    self.measure.textbbox((0, 0), line or " ", font=font)[3]
                    - self.measure.textbbox((0, 0), line or " ", font=font)[1]
                    for line in lines
                ]
                spacing = max(2, int(size * 0.18))
                total = sum(heights) + spacing * (len(lines) - 1)
                widest = max(self.measure.textlength(l, font=font) for l in lines)

                if (widest <= box_w + 1 and total <= box_h + 1) or size <= minimum:
                    break

                size = max(minimum, int(size * 0.93) - 1)

            mask = Image.new("L", layer.size, 0)
            mask_draw = ImageDraw.Draw(mask)
            cursor = (y1 - origin[1]) + max(0, (box_h - total) / 2)

            for line, line_h in zip(lines, heights):
                line_w = self.measure.textlength(line, font=font)

                if align == "left":
                    left = x1 - origin[0]
                elif align == "right":
                    left = x2 - origin[0] - line_w
                else:
                    left = (x1 - origin[0]) + (box_w - line_w) / 2

                top_offset = self.measure.textbbox((0, 0), line or " ", font=font)[1]
                mask_draw.text((left, cursor - top_offset), line, font=font, fill=255)
                cursor += line_h + spacing

            text_layer = Image.new("RGBA", layer.size, (*rgb, 0))
            text_layer.putalpha(mask.point(lambda v, a=weight_alpha: v * a // 255))
            layer.alpha_composite(text_layer)

        self._composite(layer, origin)

    def result(self):
        """The anti-aliased region.

        The canvas is drawn at SUPERSAMPLE x the final size; a box reduction
        is fast and exact for that ratio. Premultiplied alpha keeps edges
        free of dark fringes.
        """
        return self.canvas.convert("RGBa").reduce(self.ss).convert("RGBA")


def _wrap_drawing_text(draw, text, font, max_width):
    words = str(text).split()
    if not words:
        return [""]
    lines = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if draw.textlength(candidate, font=font) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


# ---------------------------------------------------------------------------
# Placement: keep the drawing in space that is really free
# ---------------------------------------------------------------------------

def find_free_area(video_size, obstacles, margin=0.02, border=0.03):
    """Largest empty rectangle left once the obstacles are removed.

    obstacles are pixel boxes (left, top, right, bottom), such as the text
    block and the product image. Returns normalized (x, y, w, h); a
    zero-sized rectangle means there is no usable space.
    """
    width, height = video_size
    cols = 64
    rows = max(12, int(round(cols * height / width)))
    cell_w, cell_h = width / cols, height / rows

    blocked = np.zeros((rows, cols), dtype=bool)
    pad = margin * min(width, height)

    for left, top, right, bottom in obstacles:
        c0 = max(0, int(math.floor((left - pad) / cell_w)))
        c1 = min(cols, int(math.ceil((right + pad) / cell_w)))
        r0 = max(0, int(math.floor((top - pad) / cell_h)))
        r1 = min(rows, int(math.ceil((bottom + pad) / cell_h)))

        if c1 > c0 and r1 > r0:
            blocked[r0:r1, c0:c1] = True

    border_cols = max(1, int(math.ceil(border * width / cell_w)))
    border_rows = max(1, int(math.ceil(border * height / cell_h)))
    blocked[:border_rows, :] = True
    blocked[rows - border_rows:, :] = True
    blocked[:, :border_cols] = True
    blocked[:, cols - border_cols:] = True

    best_score, best = 0.0, None
    heights = [0] * cols

    for row in range(rows):
        for col in range(cols):
            heights[col] = 0 if blocked[row, col] else heights[col] + 1

        stack = []

        for col in range(cols + 1):
            current = heights[col] if col < cols else 0
            start = col

            while stack and stack[-1][1] >= current:
                begin, tall = stack.pop()

                if tall > 0:
                    w_px, h_px = (col - begin) * cell_w, tall * cell_h
                    ratio = min(w_px, h_px) / max(w_px, h_px)
                    score = w_px * h_px * min(1.0, ratio * 3.0)

                    if score > best_score:
                        best_score = score
                        best = (begin, row - tall + 1, col, row + 1)

                start = begin

            stack.append((start, current))

    if best is None:
        return (0.0, 0.0, 0.0, 0.0)

    c0, r0, c1, r1 = best

    return (
        c0 * cell_w / width,
        r0 * cell_h / height,
        (c1 - c0) * cell_w / width,
        (r1 - r0) * cell_h / height,
    )


def resolve_motion_region(plan, video_size, obstacles=None):
    """Where a drawing is shown on the real slide.

    Normally this is exactly the plan's own safe area. If the slide was edited
    (text or image moved) so that the safe area now overlaps something, the
    drawing is scaled into the largest free space instead. Returns None when
    no space is left, so nothing is ever drawn over text or the product.
    """
    if hasattr(plan, "model_dump"):
        plan = plan.model_dump(mode="json")

    safe = (plan or {}).get("safe_area")

    if not isinstance(safe, dict):
        return None

    width, height = video_size
    src = (
        float(safe["x"]) * width, float(safe["y"]) * height,
        float(safe["width"]) * width, float(safe["height"]) * height,
    )

    if src[2] < 8 or src[3] < 8:
        return None

    identity = {"src": src, "dst": src, "scale": 1.0}

    if not obstacles:
        return identity

    pad = 0.004 * min(width, height)
    overlaps = any(
        src[0] < right + pad and left - pad < src[0] + src[2]
        and src[1] < bottom + pad and top - pad < src[1] + src[3]
        for left, top, right, bottom in obstacles
    )

    if not overlaps:
        return identity

    fx, fy, fw, fh = find_free_area(video_size, obstacles)

    if fw < MIN_MOTION_FREE or fh < MIN_MOTION_FREE:
        return None

    free = (fx * width, fy * height, fw * width, fh * height)
    scale = min(free[2] / src[2], free[3] / src[3], 1.0)

    if scale < 0.45:
        return None

    dst_w, dst_h = src[2] * scale, src[3] * scale

    return {
        "src": src,
        "dst": (
            free[0] + (free[2] - dst_w) / 2,
            free[1] + (free[3] - dst_h) / 2,
            dst_w, dst_h,
        ),
        "scale": scale,
    }


def _region_sample(background, box):
    """Average colour of the part of the frame a drawing sits on."""
    if background is None:
        return (40, 40, 40)

    left, top, right, bottom = [int(round(v)) for v in box]
    width, height = background.size
    left, right = max(0, left), min(width, right)
    top, bottom = max(0, top), min(height, bottom)

    if right <= left or bottom <= top:
        return (40, 40, 40)

    crop = background.crop((left, top, right, bottom)).convert("RGB")
    crop = crop.resize((16, 16), Image.Resampling.BOX)

    return tuple(
        int(value)
        for value in np.asarray(crop, dtype=np.float32).mean(axis=(0, 1))
    )


def _render_frame_sequence(
    plan,
    video_size,
    scene_time,
    background=None,
    palette_accent=None,
    scene_duration=None,
    region=None,
    font_getter=None,
):
    frames = sorted(plan.get("frames") or [], key=lambda frame: float(frame["time"]))

    if not frames:
        return None

    if len(frames) < 2:
        frames = [frames[0], dict(frames[0], time=1.0)]
        frames[0] = dict(frames[0], time=0.0)

    duration = float(scene_duration or plan.get("duration_seconds") or 0)

    if duration <= 0:
        return None

    if region is None:
        region = resolve_motion_region(plan, video_size)

    if region is None:
        return Image.new("RGBA", video_size, (0, 0, 0, 0))

    scene_time = float(scene_time)

    # The whole drawing fades in at the start of the scene and out at its end,
    # so nothing pops in or vanishes abruptly.
    fade_in = _ease(scene_time / 0.30, "ease_out")
    fade_out = _ease((duration - scene_time) / 0.40, "ease_in_out")
    scene_alpha = fade_in * fade_out

    if scene_alpha <= 0.004:
        return Image.new("RGBA", video_size, (0, 0, 0, 0))

    progress = _clamp(scene_time / max(0.5, duration * BUILD_FRACTION))

    times, order, tracks = _frame_tracks(frames)

    if progress <= times[0]:
        segment, amount = 0, 0.0
    elif progress >= times[-1]:
        segment, amount = len(times) - 2, 1.0
    else:
        segment, amount = 0, 0.0
        for index in range(len(times) - 1):
            if times[index] <= progress <= times[index + 1]:
                segment = index
                amount = (progress - times[index]) / max(
                    1e-9, times[index + 1] - times[index])
                break

    src, dst = region["src"], region["dst"]
    background_rgb = _region_sample(
        background, (dst[0], dst[1], dst[0] + dst[2], dst[1] + dst[3]))
    palette = _build_palette(
        background_rgb,
        theme_accent=palette_accent,
        user_accent=plan.get("accent_color"),
    )

    painter = _Painter(
        video_size, region, palette, background_rgb, scene_alpha,
        font_getter=font_getter,
    )

    # Parts that never move are drawn first, each fading in at its own time.
    for element in plan.get("static_elements") or []:
        item = dict(element)
        reveal = _clamp((progress - float(element.get("appear_at", 0))) / 0.12)
        item["opacity"] = float(element.get("opacity", 255)) * (
            reveal * reveal * (3 - 2 * reveal))
        item["_colors"] = {
            "stroke": (_color_spec(element, "stroke"),) * 2,
            "fill": (_color_spec(element, "fill"),) * 2,
            "amount": 0.0,
        }
        item["_texts"] = [(element.get("text", ""), 1.0)]
        painter.paint(item)

    for element_id in order:
        item = _evaluate_track(times, tracks[element_id], segment, amount)
        painter.paint(item)

    overlay = Image.new("RGBA", video_size, (0, 0, 0, 0))
    patch = painter.result()
    overlay.alpha_composite(
        patch, (max(0, int(round(dst[0]))), max(0, int(round(dst[1]))))
    )

    return overlay


def _clip_overlay_to_safe_area(overlay: Image.Image, safe_area: dict | None):
    """Remove all animation pixels outside the declared safe rectangle."""
    if not isinstance(safe_area, dict):
        return overlay
    width, height = overlay.size
    left = max(0, min(width, int(round(float(safe_area["x"]) * width))))
    top = max(0, min(height, int(round(float(safe_area["y"]) * height))))
    right = max(left, min(width, int(round((float(safe_area["x"]) + float(safe_area["width"])) * width))))
    bottom = max(top, min(height, int(round((float(safe_area["y"]) + float(safe_area["height"])) * height))))
    mask = Image.new("L", overlay.size, 0)
    ImageDraw.Draw(mask).rectangle(
        (left, top, max(left, right - 1), max(top, bottom - 1)),
        fill=255,
    )
    overlay.putalpha(ImageChops.multiply(overlay.getchannel("A"), mask))
    return overlay


def render_motion_graphics(
    plan,
    video_size: tuple[int, int],
    scene_time: float,
    background: Image.Image | None = None,
    palette_accent=None,
    scene_duration: float | None = None,
    region=None,
    font_getter=None,
) -> Image.Image:
    overlay = Image.new("RGBA", video_size, (0, 0, 0, 0))

    if not plan:
        return overlay

    if hasattr(plan, "model_dump"):
        plan = plan.model_dump(mode="json")

    if not isinstance(plan, dict) or not plan.get("enabled"):
        return overlay

    if plan.get("frames"):
        frame_overlay = _render_frame_sequence(
            plan,
            video_size,
            scene_time,
            background=background,
            palette_accent=palette_accent,
            scene_duration=scene_duration,
            region=region,
            font_getter=font_getter,
        )
        if frame_overlay is not None:
            return frame_overlay

    width, height = video_size
    short_edge = min(width, height)

    draw = ImageDraw.Draw(overlay, "RGBA")

    for element in plan.get("elements", []):
        delay = max(0.0, float(element.get("delay_seconds", 0)))
        duration = max(0.001, float(element.get("duration_seconds", 1)))

        local_time = float(scene_time) - delay

        if local_time < 0 or local_time > duration:
            continue

        progress = _clamp(local_time / duration)

        mode = element.get("animation", "draw")

        if mode == "pulse":
            alpha_factor = (
                0.62
                + 0.38 * abs(
                    math.sin(local_time * math.pi * 2 / max(duration, 0.1))
                )
            )
        elif mode == "fade":
            alpha_factor = 1 - (1 - progress) ** 3
        else:
            alpha_factor = 1.0

        state = _keyframe_state(element, progress)

        opacity = int(
            _clamp(
                state.get("opacity", element.get("opacity", 220)),
                0,
                255,
            ) * alpha_factor
        )

        if opacity <= 0:
            continue

        points = [
            _xy(point, video_size)
            for point in element.get("points", [])
        ]

        center_data = element.get("center")
        center = _xy(center_data, video_size) if center_data else None

        anchor = center or (
            points[0]
            if points
            else (int(width * 0.75), int(height * 0.50))
        )

        target_x = state.get("x")
        target_y = state.get("y")

        target = (
            int(target_x * width) if target_x is not None else anchor[0],
            int(target_y * height) if target_y is not None else anchor[1],
        )

        scale = max(0.1, float(state.get("scale", 1.0)))
        angle = math.radians(float(state.get("rotation", 0.0)))

        cos_angle = math.cos(angle)
        sin_angle = math.sin(angle)

        def transform(point):
            dx = (point[0] - anchor[0]) * scale
            dy = (point[1] - anchor[1]) * scale

            return (
                int(target[0] + dx * cos_angle - dy * sin_angle),
                int(target[1] + dx * sin_angle + dy * cos_angle),
            )

        points = [transform(point) for point in points]

        if center:
            center = transform(center)

        radius = max(
            2,
            int(float(element.get("radius", 0.02)) * short_edge * scale),
        )

        stroke = max(
            1,
            int(float(element.get("width", 0.003)) * short_edge * scale),
        )

        color_rgb = _resolve_color(
            background,
            target,
            short_edge,
            palette_accent=palette_accent,
        )

        color = (*color_rgb, opacity)

        kind = element.get("type")

        if kind in {"line", "arrow", "polyline"} and len(points) >= 2:
            visible = (
                _partial_path(points, progress)
                if mode == "draw"
                else points
            )

            if len(visible) >= 2:
                draw.line(
                    visible,
                    fill=color,
                    width=stroke,
                    joint="curve",
                )

            if kind == "arrow" and progress >= 0.98:
                x1, y1 = points[-2]
                x2, y2 = points[-1]

                angle = math.atan2(y2 - y1, x2 - x1)
                head = max(8, stroke * 4)

                draw.polygon(
                    [
                        (x2, y2),
                        (
                            x2 - head * math.cos(angle - math.pi / 6),
                            y2 - head * math.sin(angle - math.pi / 6),
                        ),
                        (
                            x2 - head * math.cos(angle + math.pi / 6),
                            y2 - head * math.sin(angle + math.pi / 6),
                        ),
                    ],
                    fill=color,
                )

        elif kind == "rectangle" and len(points) >= 2:
            x1, y1 = points[0]
            x2, y2 = points[1]

            box = (
                min(x1, x2),
                min(y1, y2),
                max(x1, x2),
                max(y1, y2),
            )

            if mode == "draw":
                left, top, right, bottom = box
                perimeter = [
                    (left, top),
                    (right, top),
                    (right, bottom),
                    (left, bottom),
                    (left, top),
                ]

                visible = _partial_path(perimeter, progress)

                if len(visible) >= 2:
                    draw.line(
                        visible,
                        fill=color,
                        width=stroke,
                        joint="curve",
                    )
            else:
                draw.rounded_rectangle(
                    box,
                    radius=max(2, stroke * 2),
                    outline=color,
                    width=stroke,
                )

        elif kind in {"circle", "ring"} and center:
            cx, cy = center
            box = (
                cx - radius,
                cy - radius,
                cx + radius,
                cy + radius,
            )

            if mode == "draw":
                draw.arc(
                    box,
                    start=-90,
                    end=-90 + 360 * progress,
                    fill=color,
                    width=stroke,
                )
            else:
                draw.ellipse(
                    box,
                    outline=color,
                    width=stroke,
                )

        elif kind == "dot" and center:
            if mode == "move" and len(points) >= 2:
                first, second = points[:2]

                center = (
                    int(first[0] + (second[0] - first[0]) * progress),
                    int(first[1] + (second[1] - first[1]) * progress),
                )

            cx, cy = center

            draw.ellipse(
                (
                    cx - radius,
                    cy - radius,
                    cx + radius,
                    cy + radius,
                ),
                fill=color,
            )

        elif kind in SEMANTIC_TYPES:
            if center:
                cx, cy = center

                box = (
                    cx - radius * 2,
                    cy - radius * 2,
                    cx + radius * 2,
                    cy + radius * 2,
                )

            elif len(points) >= 2:
                box = (
                    min(point[0] for point in points),
                    min(point[1] for point in points),
                    max(point[0] for point in points),
                    max(point[1] for point in points),
                )

            else:
                continue

            _draw_component(
                draw,
                kind,
                box,
                color,
                stroke,
                progress,
                element.get("config") or {},
                opacity,
            )

    return _clip_overlay_to_safe_area(overlay, plan.get("safe_area"))