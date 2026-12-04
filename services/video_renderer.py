from pathlib import Path
import math
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from moviepy import AudioFileClip, VideoClip, concatenate_videoclips
from proglog import ProgressBarLogger
from services.animation_renderer import render_motion_graphics, resolve_motion_region

BASE_DIR = Path(__file__).resolve().parent.parent
IMAGE_DIR = BASE_DIR / "assets" / "images"
OUTPUT_DIR = BASE_DIR / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

VIDEO_DIMENSIONS = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}
VIDEO_RESOLUTION_SHORT_EDGES = {
    "480p": 480,
    "720p": 720,
    "1080p": 1080,
    "1440p": 1440,
    "2160p": 2160,
}
FPS = 24
FRAME_TOLERANCE = 1 / FPS + 0.02
FONT_PATHS = [
    Path("C:/Windows/Fonts/arial.ttf"),
    Path("C:/Windows/Fonts/segoeui.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]
BOLD_FONT_PATHS = [
    Path("C:/Windows/Fonts/arialbd.ttf"),
    Path("C:/Windows/Fonts/seguisb.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]


def get_video_dimensions(aspect_ratio: str, video_resolution: str = "1080p") -> tuple[int, int]:
    if aspect_ratio not in VIDEO_DIMENSIONS:
        raise ValueError("Unsupported aspect ratio.")
    if video_resolution not in VIDEO_RESOLUTION_SHORT_EDGES:
        raise ValueError("Unsupported video resolution.")

    base_width, base_height = VIDEO_DIMENSIONS[aspect_ratio]
    scale = VIDEO_RESOLUTION_SHORT_EDGES[video_resolution] / min(base_width, base_height)
    width = round(base_width * scale / 2) * 2
    height = round(base_height * scale / 2) * 2
    return width, height


FONT_FAMILY_PATHS = {
    "Arial": {
        "regular": [Path("C:/Windows/Fonts/arial.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")],
        "bold": [Path("C:/Windows/Fonts/arialbd.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")],
    },
    "Calibri": {
        "regular": [Path("C:/Windows/Fonts/calibri.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")],
        "bold": [Path("C:/Windows/Fonts/calibrib.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")],
    },
    "Cambria": {
        "regular": [Path("C:/Windows/Fonts/cambria.ttc"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf")],
        "bold": [Path("C:/Windows/Fonts/cambriab.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf")],
    },
    "Candara": {
        "regular": [Path("C:/Windows/Fonts/Candara.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")],
        "bold": [Path("C:/Windows/Fonts/Candarab.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")],
    },
    "Comic Sans MS": {
        "regular": [Path("C:/Windows/Fonts/comic.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")],
        "bold": [Path("C:/Windows/Fonts/comicbd.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")],
    },
    "Consolas": {
        "regular": [Path("C:/Windows/Fonts/consola.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")],
        "bold": [Path("C:/Windows/Fonts/consolab.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf")],
    },
    "Constantia": {
        "regular": [Path("C:/Windows/Fonts/constan.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf")],
        "bold": [Path("C:/Windows/Fonts/constanb.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf")],
    },
    "Corbel": {
        "regular": [Path("C:/Windows/Fonts/corbel.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")],
        "bold": [Path("C:/Windows/Fonts/corbelb.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")],
    },
    "Courier New": {
        "regular": [Path("C:/Windows/Fonts/cour.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")],
        "bold": [Path("C:/Windows/Fonts/courbd.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf")],
    },
    "Franklin Gothic Medium": {
        "regular": [Path("C:/Windows/Fonts/framd.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")],
        "bold": [Path("C:/Windows/Fonts/FRAMDCN.TTF"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")],
    },
    "Georgia": {
        "regular": [Path("C:/Windows/Fonts/georgia.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf")],
        "bold": [Path("C:/Windows/Fonts/georgiab.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf")],
    },
    "Impact": {
        "regular": [Path("C:/Windows/Fonts/impact.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")],
        "bold": [Path("C:/Windows/Fonts/impact.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")],
    },
    "Segoe UI": {
        "regular": [Path("C:/Windows/Fonts/segoeui.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")],
        "bold": [Path("C:/Windows/Fonts/segoeuib.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")],
    },
    "Times New Roman": {
        "regular": [Path("C:/Windows/Fonts/times.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf")],
        "bold": [Path("C:/Windows/Fonts/timesbd.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf")],
    },
    "Verdana": {
        "regular": [Path("C:/Windows/Fonts/verdana.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")],
        "bold": [Path("C:/Windows/Fonts/verdanab.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")],
    },
}


class _RenderProgressLogger(ProgressBarLogger):
    def __init__(self, progress_callback: Callable[[float], None]):
        super().__init__(logged_bars=[])
        self.progress_callback = progress_callback
        self.last_percent = -1

    def bars_callback(self, bar, attr, value, old_value=None):
        if bar != "frame_index" or attr != "index":
            return
        total = self.bars[bar]["total"]
        if not total:
            return
        fraction = min(1.0, max(0.0, value / total))
        percent = int(fraction * 100)
        if percent != self.last_percent:
            self.last_percent = percent
            self.progress_callback(fraction)


STYLE_THEMES = {
    "modern": {"panel": (17, 25, 39), "accent": (70, 190, 220), "text": (250, 252, 255), "muted": (218, 226, 235), "overlay": 82, "accent_bar": True},
    "minimal": {"panel": (246, 246, 242), "accent": (35, 35, 35), "text": (24, 27, 31), "muted": (72, 76, 80), "overlay": 25, "accent_bar": True},
    "cinematic": {"panel": (12, 16, 23), "accent": (218, 170, 91), "text": (255, 250, 240), "muted": (224, 218, 207), "overlay": 112, "accent_bar": False},
    "luxury": {"panel": (20, 19, 21), "accent": (196, 164, 105), "text": (250, 244, 230), "muted": (218, 208, 190), "overlay": 96, "accent_bar": True},
    "playful": {"panel": (31, 26, 54), "accent": (255, 190, 74), "text": (255, 255, 255), "muted": (235, 229, 255), "overlay": 68, "accent_bar": True},
    "energetic": {"panel": (38, 18, 34), "accent": (255, 91, 54), "text": (255, 250, 246), "muted": (255, 220, 210), "overlay": 88, "accent_bar": True},
    "tech": {"panel": (8, 22, 35), "accent": (0, 220, 190), "text": (240, 252, 255), "muted": (188, 216, 226), "overlay": 90, "accent_bar": True},
    "corporate": {"panel": (20, 35, 55), "accent": (75, 145, 220), "text": (255, 255, 255), "muted": (220, 230, 240), "overlay": 88, "accent_bar": True},
    "bold": {"panel": (22, 22, 25), "accent": (255, 75, 55), "text": (255, 255, 255), "muted": (235, 235, 235), "overlay": 100, "accent_bar": True},
    "documentary": {"panel": (28, 31, 29), "accent": (179, 194, 156), "text": (250, 250, 242), "muted": (218, 222, 211), "overlay": 90, "accent_bar": False},
}

TONE_ACCENTS = {
    "professional": "#4B91DC",
    "friendly": "#55B89B",
    "persuasive": "#D99A2B",
    "exciting": "#FB6542",
    "informative": "#5C8EB8",
}


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    if not isinstance(value, str) or len(value) != 7 or value[0] != "#":
        raise ValueError("Palette colors must use #RRGGBB format.")
    try:
        return tuple(int(value[index:index + 2], 16) for index in (1, 3, 5))
    except ValueError as error:
        raise ValueError("Palette colors must use #RRGGBB format.") from error


def _rgb_to_hex(value: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*value)


def resolve_style(
    style: str | None,
    tone: str | None = None,
    palette: dict[str, Any] | None = None,
) -> dict:
    value = (style or "modern").strip().lower()
    aliases = {
        "high energy": "energetic", "dynamic": "energetic", "vibrant": "energetic",
        "fun": "playful", "whimsical": "playful", "minimalist": "minimal",
        "high-end": "luxury", "premium": "luxury", "technology": "tech",
        "futuristic": "tech", "business": "corporate", "dramatic": "cinematic",
    }
    value = aliases.get(value, value)
    for key, theme in STYLE_THEMES.items():
        if key in value:
            resolved = theme.copy()
            break
    else:
        resolved = STYLE_THEMES["modern"].copy()

    tone_accent = TONE_ACCENTS.get((tone or "").strip().lower())
    if tone_accent:
        resolved["accent"] = _hex_to_rgb(tone_accent)

    if palette is not None:
        if not isinstance(palette, dict):
            raise ValueError("Palette must be an object containing color values.")
        palette_fields = {
            "background": "panel",
            "accent": "accent",
            "text": "text",
            "muted": "muted",
        }
        required_fields = set(palette_fields)
        allowed_fields = required_fields | {
            "background_type",
            "background_colors",
            "background_angle",
        }
        if not required_fields.issubset(palette) or set(palette) - allowed_fields:
            raise ValueError("Palette must include background, accent, text, and muted colors.")
        for field, theme_key in palette_fields.items():
            resolved[theme_key] = _hex_to_rgb(palette[field])

        background_type = palette.get("background_type")
        if background_type is not None:
            if not isinstance(background_type, str) or background_type not in {"solid", "linear", "radial"}:
                raise ValueError("Background type must be solid, linear, or radial.")
            raw_colors = palette.get("background_colors", [palette["background"], palette["accent"]])
            if not isinstance(raw_colors, list) or len(raw_colors) not in {2, 3}:
                raise ValueError("Gradient backgrounds require two or three color stops.")
            background_colors = [_hex_to_rgb(color) for color in raw_colors]
            angle = palette.get("background_angle", 0)
            if type(angle) is not int or not 0 <= angle <= 359:
                raise ValueError("Background angle must be an integer from 0 to 359.")
            resolved["background_type"] = background_type
            resolved["background_colors"] = background_colors
            resolved["background_angle"] = angle
            if background_type in {"linear", "radial"}:
                resolved["panel"] = background_colors[0]
        elif any(
            field in palette
            for field in ("background_colors", "background_angle")
        ):
            raise ValueError("Gradient settings require a background type.")
    return resolved


def resolve_palette(style: str | None, tone: str | None = None) -> dict[str, Any]:
    theme = resolve_style(style, tone)
    background = _rgb_to_hex(theme["panel"])
    accent = _rgb_to_hex(theme["accent"])
    return {
        "background": background,
        "accent": accent,
        "text": _rgb_to_hex(theme["text"]),
        "muted": _rgb_to_hex(theme["muted"]),
        "background_type": "solid",
        "background_colors": [background, accent],
        "background_angle": 0,
    }


def get_font(size: int, bold: bool = False, font_family: str = "Arial"):
    family_paths = FONT_FAMILY_PATHS.get(font_family)
    if family_paths is None:
        raise ValueError(f"Unsupported font family: {font_family}")
    paths = family_paths["bold" if bold else "regular"]
    fallback_paths = BOLD_FONT_PATHS if bold else FONT_PATHS
    for path in (*paths, *fallback_paths):
        try:
            if path.is_file():
                return ImageFont.truetype(str(path), max(12, int(size)))
        except OSError:
            pass
    return ImageFont.load_default()


def wrap_text(draw, text: str, font, max_width: int):
    words = str(text).split()
    lines, current = [], ""
    for word in words:
        if draw.textbbox((0, 0), word, font=font)[2] > max_width:
            if current:
                lines.append(current)
                current = ""
            chunks = []
            chunk = ""
            for character in word:
                candidate = chunk + character
                if draw.textbbox((0, 0), candidate, font=font)[2] <= max_width:
                    chunk = candidate
                else:
                    if chunk:
                        chunks.append(chunk)
                    chunk = character
            if chunk:
                chunks.append(chunk)
            lines.extend(chunks)
            continue
        candidate = f"{current} {word}".strip()
        if draw.textbbox((0, 0), candidate, font=font)[2] <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def _lines_height(draw, lines, font, spacing):
    return sum(max(1, draw.textbbox((0, 0), line, font=font)[3]) + spacing for line in lines)


def load_product_image(
    filename: str,
    size: tuple[int, int],
    fit: str = "cover",
    background: tuple[int, int, int] | None = (0, 0, 0),
):
    if Path(filename).name != filename:
        raise ValueError("Invalid image filename in storyboard.")
    image_path = IMAGE_DIR / filename
    if not image_path.is_file():
        raise ValueError(f"Product image not found: {filename}")
    with Image.open(image_path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        if fit == "cover":
            return ImageOps.fit(image, size, method=Image.Resampling.LANCZOS)
        if fit == "contain":
            fitted = ImageOps.contain(image, size, method=Image.Resampling.LANCZOS)
            canvas = Image.new(
                "RGBA" if background is None else "RGB",
                size,
                (0, 0, 0, 0) if background is None else background,
            )
            if background is None:
                fitted = fitted.convert("RGBA")
            canvas.paste(
                fitted,
                ((size[0] - fitted.width) // 2, (size[1] - fitted.height) // 2),
            )
            return canvas
        if fit == "stretch":
            return image.resize(size, resample=Image.Resampling.LANCZOS)
        raise ValueError(f"Unsupported image fit mode: {fit}")


def load_cropped_product_image(
    filename: str,
    size: tuple[int, int],
    crop: dict[str, float],
    fit: str = "cover",
    background: tuple[int, int, int] | None = (0, 0, 0),
):
    if Path(filename).name != filename:
        raise ValueError("Invalid image filename in storyboard.")
    image_path = IMAGE_DIR / filename
    if not image_path.is_file():
        raise ValueError(f"Product image not found: {filename}")

    crop_x = float(crop.get("x", 0))
    crop_y = float(crop.get("y", 0))
    crop_width = float(crop.get("width", 1))
    crop_height = float(crop.get("height", 1))
    if (
        not 0 <= crop_x <= 1
        or not 0 <= crop_y <= 1
        or not 0 < crop_width <= 1
        or not 0 < crop_height <= 1
        or crop_x + crop_width > 1
        or crop_y + crop_height > 1
    ):
        raise ValueError("Invalid image crop in storyboard.")

    base_image = load_product_image(filename, size, fit=fit, background=background)
    target_width, target_height = size
    left = round(crop_x * target_width)
    top = round(crop_y * target_height)
    right = min(target_width, max(left + 1, round((crop_x + crop_width) * target_width)))
    bottom = min(target_height, max(top + 1, round((crop_y + crop_height) * target_height)))
    selected = base_image.crop((left, top, right, bottom))
    if fit == "cover":
        return ImageOps.fit(selected, size, method=Image.Resampling.LANCZOS)
    if fit == "contain":
        fitted = ImageOps.contain(selected, size, method=Image.Resampling.LANCZOS)
        canvas = Image.new(
            "RGBA" if background is None else "RGB",
            size,
            (0, 0, 0, 0) if background is None else background,
        )
        if background is None:
            fitted = fitted.convert("RGBA")
        canvas.paste(
            fitted,
            ((size[0] - fitted.width) // 2, (size[1] - fitted.height) // 2),
        )
        return canvas
    if fit == "stretch":
        return selected.resize(size, resample=Image.Resampling.LANCZOS)
    raise ValueError(f"Unsupported image fit mode: {fit}")


IMAGE_PANEL_LAYOUTS = {
    "split_left",
    "split_right",
    "image_top",
    "image_bottom",
    "square_stack",
    "square_split_left",
    "square_split_right",
    "square_split_cards",
    "landscape_split_left",
    "landscape_split_right",
    "landscape_image_banner",
    "landscape_split_cards",
    "portrait_stack",
    "portrait_split_cards",
    "portrait_image_text_rows",
}
def _image_panel_geometry(layout: str, video_size: tuple[int, int]):
    width, height = video_size
    side_layouts = {
        "split_left": ("left", .55),
        "split_right": ("right", .55),
        "square_split_left": ("left", .52),
        "square_split_right": ("right", .52),
        "square_split_cards": ("left", .54),
        "landscape_split_left": ("left", .60),
        "landscape_split_right": ("right", .60),
        "landscape_split_cards": ("left", .43),
        "portrait_image_text_rows": ("left", .40),
    }
    top_layouts = {
        "image_top": ("top", .55),
        "image_bottom": ("bottom", .55),
        "square_stack": ("top", .50),
        "landscape_image_banner": ("top", .56),
        "portrait_stack": ("top", .48),
        "portrait_split_cards": ("top", .43),
    }
    if layout in side_layouts:
        image_side, image_fraction = side_layouts[layout]
        image_width = int(width * image_fraction)
        text_width = width - image_width
        if image_side == "left":
            image_position = (0, 0)
            text_region = (image_width, 0, text_width, height)
        else:
            image_position = (text_width, 0)
            text_region = (0, 0, text_width, height)
        return (image_width, height), image_position, text_region
    if layout in top_layouts:
        image_side, image_fraction = top_layouts[layout]
        image_height = int(height * image_fraction)
        text_height = height - image_height
        if image_side == "top":
            image_position = (0, 0)
            text_region = (0, image_height, width, text_height)
        else:
            image_position = (0, text_height)
            text_region = (0, 0, width, text_height)
        return (width, image_height), image_position, text_region
    raise ValueError(f"Unsupported split scene layout: {layout}")


def _pixel_bounds(bounds: dict | None, video_size: tuple[int, int]):
    if bounds is None:
        return None
    width, height = video_size
    left = round(float(bounds["x"]) * width)
    top = round(float(bounds["y"]) * height)
    right = round((float(bounds["x"]) + float(bounds["width"])) * width)
    bottom = round((float(bounds["y"]) + float(bounds["height"])) * height)
    left = min(max(0, left), width - 1)
    top = min(max(0, top), height - 1)
    right = min(max(left + 1, right), width)
    bottom = min(max(top + 1, bottom), height)
    return left, top, right - left, bottom - top


def create_palette_background(video_size: tuple[int, int], theme: dict) -> Image.Image:
    width, height = video_size
    background_type = theme.get("background_type")
    if background_type == "solid":
        return Image.new("RGB", video_size, theme["panel"])
    if background_type not in {"linear", "radial"}:
        return Image.new("RGB", video_size, theme["panel"])

    x_coords, y_coords = np.meshgrid(
        np.arange(width, dtype=np.float32),
        np.arange(height, dtype=np.float32),
    )
    center_x = (width - 1) / 2
    center_y = (height - 1) / 2
    if background_type == "radial":
        distances = np.sqrt((x_coords - center_x) ** 2 + (y_coords - center_y) ** 2)
        max_distance = math.sqrt(center_x**2 + center_y**2)
        positions = distances / max_distance if max_distance else np.zeros_like(distances)
    else:
        angle = math.radians(theme.get("background_angle", 0))
        direction_x = math.cos(angle)
        direction_y = math.sin(angle)
        extent = abs(direction_x) * center_x + abs(direction_y) * center_y
        projection = (x_coords - center_x) * direction_x + (y_coords - center_y) * direction_y
        positions = (projection + extent) / (2 * extent) if extent else np.zeros_like(projection)

    stops = np.asarray(theme["background_colors"], dtype=np.float32)
    scaled_positions = np.clip(positions, 0, 1) * (len(stops) - 1)
    lower_indices = np.minimum(scaled_positions.astype(np.int32), len(stops) - 2)
    blend = (scaled_positions - lower_indices)[..., None]
    pixels = stops[lower_indices] * (1 - blend) + stops[lower_indices + 1] * blend
    return Image.fromarray(np.rint(pixels).astype(np.uint8))


def create_image_free_background(video_size: tuple[int, int], theme: dict) -> Image.Image:
    if theme.get("background_type") in {"solid", "linear", "radial"}:
        return create_palette_background(video_size, theme)

    width, height = video_size
    accent_color = tuple(int(channel) for channel in theme["accent"])
    accent = np.asarray(accent_color, dtype=np.float32)
    panel = np.asarray(theme["panel"], dtype=np.float32)
    blend = np.linspace(0.0, 0.055, height, dtype=np.float32)[:, None]
    rows = (panel[None, :] * (1.0 - blend) + accent[None, :] * blend).astype(np.uint8)
    gradient = np.broadcast_to(rows[:, None, :], (height, width, 3)).copy()
    base = Image.fromarray(gradient, mode="RGB")
    decoration = Image.new("RGBA", video_size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(decoration)
    radius = int(min(width, height) * 0.34)
    draw.ellipse((width-radius, -radius//2, width+radius, int(radius*1.5)),
                 outline=(*accent_color, 34), width=max(3, int(min(width, height)*0.008)))
    draw.ellipse((width-int(radius*.72), int(height*.12), width+int(radius*.72), int(height*1.12)),
                 outline=(*accent_color, 20), width=max(2, int(min(width, height)*0.004)))
    return Image.alpha_composite(base.convert("RGBA"), decoration).convert("RGB")


def _make_text_layers(
    scene: dict,
    video_size: tuple[int, int],
    theme: dict,
    split: bool,
    header_font_family: str = "Arial",
    header_text_size: int = 62,
    content_font_family: str = "Arial",
    content_text_size: int = 28,
    text_bounds: tuple[int, int, int, int] | None = None,
):
    """
    Return [backing_panel, title_layer, caption_layer, point_layers...].
    Split-layout text remains transparent over the shared scene background.
    Full-screen image layouts get a readable backing panel beneath their text.
    """
    width, height = video_size
    points = [str(p).strip() for p in (scene.get("points") or []) if p and str(p).strip()]
    # The CTA slide still has a non-empty points field for schema/data integrity,
    # but its visual ending must contain only the exact CTA text.
    if scene.get("is_call_to_action"):
        points = []
    points = points[:4 if not scene.get("image_filename") else 3]
    count = len(points)

    if text_bounds is not None:
        text_panel_x, text_panel_y, text_width, text_height = text_bounds
        panel_margin_x = int(text_width * .07)
        panel_margin_y = int(text_height * .07)
        text_x = text_panel_x + panel_margin_x
        available_width = max(1, int(text_width * .86))
        area_top = text_panel_y + panel_margin_y
        area_bottom = text_panel_y + text_height - panel_margin_y
        fit_scale = min(1.0, text_height / max(1, height * .42))
        scaled_header_size = header_text_size * height / 1080 * fit_scale
        scaled_content_size = content_text_size * height / 1080 * fit_scale
        title_size = max(8, int(scaled_header_size * (.91 if count >= 3 else .993)))
        caption_size = max(8, int(scaled_content_size))
        point_size = max(8, int(scaled_content_size * (.90 if count >= 3 else 1)))
    elif split:
        _, _, (text_panel_x, text_panel_y, text_width, text_height) = _image_panel_geometry(
            scene["layout"], video_size
        )
        panel_margin_x = int(text_width * .09)
        panel_margin_y = int(text_height * .075)
        text_x = text_panel_x + panel_margin_x
        available_width = max(100, int(text_width * .82))
        area_top = text_panel_y + panel_margin_y
        area_bottom = text_panel_y + text_height - panel_margin_y
        scaled_header_size = header_text_size * height / 1080
        scaled_content_size = content_text_size * height / 1080
        title_size = int(scaled_header_size * (.91 if count >= 3 else .993))
        caption_size = int(scaled_content_size)
        point_size = int(scaled_content_size * (.90 if count >= 3 else 1))
    else:
        margin = int(width * .10)
        available_width = int(width * .76)
        # Right positions move the whole text group to the right, but do
        # not change the panel width or permit it to leave the video frame.
        text_x = width - margin - available_width if scene.get("text_position", "").endswith("right") else margin
        scaled_header_size = header_text_size * height / 1080
        scaled_content_size = content_text_size * height / 1080
        title_size = int(scaled_header_size * (.99 if count >= 3 else 1.11))
        caption_size = int(scaled_content_size * 1.08)
        point_size = int(scaled_content_size * (1 if count >= 3 else 1.12))
        area_top = int(height * .10)
        area_bottom = height - area_top

    title_font = get_font(title_size, True, header_font_family)
    caption_font = get_font(caption_size, font_family=content_font_family)
    point_font = get_font(point_size, font_family=content_font_family)
    measure = ImageDraw.Draw(Image.new("RGBA", (2, 2)))
    title_lines = wrap_text(measure, scene["title"].strip(), title_font, available_width)
    caption_lines = wrap_text(measure, scene["caption"].strip(), caption_font, available_width)
    point_lines = [
        wrap_text(measure, point, point_font, max(1, available_width - int(width*.025)))
        for point in points
    ]

    title_gap = int(height * .012)
    caption_gap = int(height * .008)
    point_gap = int(height * .014)
    title_h = _lines_height(measure, title_lines, title_font, title_gap)
    caption_h = _lines_height(measure, caption_lines, caption_font, caption_gap)
    points_h = sum(_lines_height(measure, lines, point_font, int(height*.006)) for lines in point_lines)
    total_h = title_h + int(height*.018) + caption_h
    if point_lines:
        total_h += int(height*.025) + points_h + point_gap * max(0, len(point_lines)-1)

    position = scene.get("text_position", "center")
    free_space = max(0, area_bottom - area_top - total_h)
    if position.startswith("top"):
        y = area_top + int(free_space * .28)
    elif position == "center":
        y = max(area_top, area_top + (area_bottom - area_top - total_h)//2)
    else:
        y = area_top + int(free_space * .72)
    y = max(area_top, min(y, area_bottom-total_h))

    layers = []

    # Text backing is reserved for full-bleed images where the background may
    # otherwise make the text difficult to read.
    backing = Image.new("RGBA", video_size, (0, 0, 0, 0))
    has_full_image_background = (
        scene.get("layout") == "full_screen_overlay"
        and bool(scene.get("image_filename"))
    )
    if text_bounds is not None:
        panel_x, panel_y, panel_width, panel_height = text_bounds
        if has_full_image_background:
            panel_draw = ImageDraw.Draw(backing)
            panel_draw.rounded_rectangle(
                (panel_x, panel_y, panel_x + panel_width, panel_y + panel_height),
                radius=max(8, int(min(width, height) * .018)),
                fill=(*theme["panel"], 232),
                outline=(*theme["accent"], 170),
                width=max(2, int(min(width, height) * .002)),
            )
    elif not split and has_full_image_background:
        pad_x = int(width * .035)
        pad_y = int(height * .035)
        left = max(0, text_x-pad_x)
        top = max(0, y-pad_y)
        right = min(width, text_x+available_width+pad_x)
        bottom = min(height, y+total_h+pad_y)
        panel_draw = ImageDraw.Draw(backing)
        panel_alpha = 224
        panel_fill = (*theme["panel"], panel_alpha)
        panel_draw.rounded_rectangle(
            (left, top, right, bottom),
            radius=max(12, int(min(width, height)*.025)),
            fill=panel_fill,
            outline=(*theme["accent"], 150),
            width=max(2, int(min(width, height)*.002)),
        )
    layers.append(backing)

    def add_text_layer(lines, font, fill, line_spacing, x, y_pos, bullet=False):
        layer = Image.new("RGBA", video_size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        current_y = y_pos
        for line_index, line in enumerate(lines):
            if bullet and line_index == 0:
                bullet_x = x - int(width*.022)
                bullet_y = current_y + max(4, int(font.size*.38))
                radius = max(4, int(font.size*.10))
                draw.ellipse((bullet_x-radius, bullet_y-radius, bullet_x+radius, bullet_y+radius),
                             fill=theme["accent"])
            draw.text((x, current_y), line, font=font, fill=fill,
                      stroke_width=1, stroke_fill=(0, 0, 0, 150))
            current_y += draw.textbbox((0, 0), line, font=font)[3] + line_spacing
        layers.append(layer)
        return current_y

    title_layer = Image.new("RGBA", video_size, (0, 0, 0, 0))
    title_draw = ImageDraw.Draw(title_layer)
    if theme["accent_bar"]:
        bar_w = max(5, int(width*.009))
        bar_x = text_x-int(width*.026)
        title_draw.rounded_rectangle(
            (bar_x, y, bar_x+bar_w, y+max(28, int(height*.075))),
            radius=max(2, int(width*.003)), fill=theme["accent"],
        )
    current_y = y
    for line in title_lines:
        title_draw.text((text_x, current_y), line, font=title_font, fill=theme["text"],
                        stroke_width=1, stroke_fill=(0, 0, 0, 150))
        current_y += title_draw.textbbox((0, 0), line, font=title_font)[3] + title_gap
    layers.append(title_layer)

    current_y += int(height*.012)
    current_y = add_text_layer(caption_lines, caption_font, theme["muted"], caption_gap, text_x, current_y)
    if point_lines:
        current_y += int(height*.018)
        for lines in point_lines:
            current_y = add_text_layer(
                lines, point_font, theme["text"], int(height*.006), text_x, current_y, bullet=True
            )
            current_y += point_gap

    return layers


def create_scene_layers(
    scene: dict,
    video_size: tuple[int, int],
    video_style: str = "Modern",
    palette: dict[str, Any] | None = None,
    header_font_family: str = "Arial",
    header_text_size: int = 62,
    content_font_family: str = "Arial",
    content_text_size: int = 28,
):
    theme = resolve_style(video_style, palette=palette)
    layout = scene["layout"]
    filename = scene.get("image_filename")
    motion_plan = scene.get("motion_graphics") or {}
    if hasattr(motion_plan, "model_dump"):
        motion_plan = motion_plan.model_dump(mode="json")
    large_motion_graphics = (
        isinstance(motion_plan, dict)
        and motion_plan.get("enabled")
        and motion_plan.get("placement", "filler") == "large"
        and layout in IMAGE_PANEL_LAYOUTS
    )
    show_product_image = bool(filename) and not large_motion_graphics
    image_bounds = _pixel_bounds(scene.get("image_bounds"), video_size)
    text_bounds = _pixel_bounds(scene.get("text_bounds"), video_size)

    if image_bounds is not None or text_bounds is not None:
        background = (
            create_image_free_background(video_size, theme)
            if not show_product_image
            else create_palette_background(video_size, theme)
        )
        if show_product_image and image_bounds is not None:
            image_x, image_y, image_width, image_height = image_bounds
            image_crop = scene.get("image_crop")
            image_fit = "cover" if layout == "full_screen_overlay" else "stretch"
            if image_crop is not None:
                product_image = load_cropped_product_image(
                    filename,
                    (image_width, image_height),
                    image_crop,
                    fit=image_fit,
                    background=None,
                ).convert("RGBA")
            else:
                product_image = load_product_image(
                    filename,
                    (image_width, image_height),
                    fit=image_fit,
                    background=None,
                ).convert("RGBA")
            background.paste(product_image, (image_x, image_y), product_image)

        text_layers = _make_text_layers(
            scene,
            video_size,
            theme,
            split=text_bounds is not None or layout in IMAGE_PANEL_LAYOUTS,
            header_font_family=header_font_family,
            header_text_size=header_text_size,
            content_font_family=content_font_family,
            content_text_size=content_text_size,
            text_bounds=text_bounds,
        )
        return background, text_layers

    if layout == "full_screen_overlay" or not filename:
        if filename:
            background = load_product_image(filename, video_size)
        else:
            background = create_image_free_background(video_size, theme)
        text_layers = _make_text_layers(
            scene,
            video_size,
            theme,
            # A selected large animation reserves the opposite panel for text
            # even when the product has no uploaded image. Without this, the
            # full-width text would overlap the animation's declared safe area.
            split=large_motion_graphics,
            header_font_family=header_font_family,
            header_text_size=header_text_size,
            content_font_family=content_font_family,
            content_text_size=content_text_size,
        )
        return background, text_layers

    if layout in IMAGE_PANEL_LAYOUTS:
        background = create_palette_background(video_size, theme)
        if show_product_image:
            image_size, image_position, _ = _image_panel_geometry(layout, video_size)
            product_image = load_product_image(
                filename, image_size, fit="contain", background=None
            )
            background.paste(product_image, image_position, product_image)
        text_layers = _make_text_layers(
            scene,
            video_size,
            theme,
            split=True,
            header_font_family=header_font_family,
            header_text_size=header_text_size,
            content_font_family=content_font_family,
            content_text_size=content_text_size,
        )
        return background, text_layers

    raise ValueError(f"Unsupported scene layout: {layout}")


def create_scene_image(
    scene: dict,
    video_size: tuple[int, int],
    video_style: str = "Modern",
    palette: dict[str, Any] | None = None,
    header_font_family: str = "Arial",
    header_text_size: int = 62,
    content_font_family: str = "Arial",
    content_text_size: int = 28,
):
    """Backward-compatible static composition helper."""
    background, text_layers = create_scene_layers(
        scene,
        video_size,
        video_style,
        palette,
        header_font_family,
        header_text_size,
        content_font_family,
        content_text_size,
    )
    composed = background.convert("RGBA")
    for layer in text_layers:
        composed = Image.alpha_composite(composed, layer)
    return composed.convert("RGB")


def animate_image_layer(image: Image.Image, animation: str, progress: float):
    width, height = image.size
    animation = (animation or "none").lower()
    p = min(1.0, max(0.0, progress))
    if animation in ("zoom_in", "zoom_out", "pop"):
        if animation == "pop":
            animation = "zoom_in"
        scale = 1.0 + .045*p if animation == "zoom_in" else 1.045-.045*p
        resized = image.resize((int(width*scale), int(height*scale)), Image.Resampling.LANCZOS)
        return resized.crop(((resized.width-width)//2, (resized.height-height)//2,
                             (resized.width+width)//2, (resized.height+height)//2))
    if animation in ("pan_left", "pan_right", "pan_up", "pan_down"):
        scale = 1.06
        resized = image.resize((int(width*scale), int(height*scale)), Image.Resampling.LANCZOS)
        max_x, max_y = resized.width-width, resized.height-height
        x = int(max_x*(1-p)) if animation == "pan_left" else int(max_x*p) if animation == "pan_right" else max_x//2
        y = int(max_y*(1-p)) if animation == "pan_up" else int(max_y*p) if animation == "pan_down" else max_y//2
        return resized.crop((x, y, x+width, y+height))
    if animation == "slide_left":
        return animate_image_layer(image, "pan_left", p)
    if animation == "slide_right":
        return animate_image_layer(image, "pan_right", p)
    return image


def animate_text_layer(layer: Image.Image, animation: str, progress: float):
    width, height = layer.size
    p = min(1.0, max(0.0, progress))
    animation = (animation or "fade").lower()
    if animation == "none":
        animation = "fade"
    eased = 1.0 - (1.0-p)**3
    alpha = layer.getchannel("A").point(lambda value: int(value*eased))
    animated = layer.copy()
    animated.putalpha(alpha)
    max_offset = max(20, min(80, int(height*.045)))
    if animation in ("rise", "slide_left", "slide_right"):
        offset = int((1.0-eased)*max_offset)
        if animation == "slide_left":
            dx, dy = -offset, 0
        elif animation == "slide_right":
            dx, dy = offset, 0
        else:
            dx, dy = 0, offset
        shifted = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        shifted.alpha_composite(animated, (dx, dy))
        return shifted
    if animation == "pop":
        scale = .90 + .10*eased
        resized = animated.resize((max(1, int(width*scale)), max(1, int(height*scale))), Image.Resampling.LANCZOS)
        result = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        result.alpha_composite(resized, ((width-resized.width)//2, (height-resized.height)//2))
        return result
    return animated


def _transition_frame(previous: Image.Image, current: Image.Image, kind: str, progress: float):
    width, height = current.size
    p = min(1.0, max(0.0, progress))
    kind = (kind or "crossfade").lower()
    if kind in ("crossfade", "fade"):
        return Image.blend(previous, current, p)
    if kind == "slide_left":
        frame = Image.new("RGB", (width, height)); frame.paste(previous, (-int(width*p), 0)); frame.paste(current, (int(width*(1-p)), 0)); return frame
    if kind == "slide_right":
        frame = Image.new("RGB", (width, height)); frame.paste(previous, (int(width*p), 0)); frame.paste(current, (-int(width*(1-p)), 0)); return frame
    if kind == "slide_up":
        frame = Image.new("RGB", (width, height)); frame.paste(previous, (0, -int(height*p))); frame.paste(current, (0, int(height*(1-p)))); return frame
    if kind == "slide_down":
        frame = Image.new("RGB", (width, height)); frame.paste(previous, (0, int(height*p))); frame.paste(current, (0, -int(height*(1-p)))); return frame
    if kind in ("wipe_left", "wipe_right"):
        frame = previous.copy(); cut = int(width*p)
        if kind == "wipe_left" and cut > 0:
            frame.paste(current.crop((0, 0, cut, height)), (0, 0))
        elif kind == "wipe_right" and cut < width:
            frame.paste(current.crop((cut, 0, width, height)), (cut, 0))
        return frame
    if kind == "zoom":
        scale = .88+.12*p
        resized = current.resize((max(1, int(width*scale)), max(1, int(height*scale))), Image.Resampling.LANCZOS)
        layer = Image.new("RGB", (width, height)); layer.paste(resized, ((width-resized.width)//2, (height-resized.height)//2))
        return Image.blend(previous, layer, p)
    return Image.blend(previous, current, p)



def scene_motion_obstacles(
    scene: dict,
    video_size: tuple[int, int],
    text_layers: list,
    show_product_image: bool,
):
    """Pixel boxes that motion graphics must never be drawn over.

    These are the real text block and, when it is shown, the product image,
    so a drawing is only ever placed in genuinely empty space - even after
    the storyboard has been edited.
    """
    width, height = video_size
    obstacles = []

    for layer in text_layers:
        box = layer.getchannel("A").getbbox()

        if box:
            obstacles.append(box)

    if not show_product_image:
        return obstacles

    layout = scene.get("layout")
    image_bounds = _pixel_bounds(scene.get("image_bounds"), video_size)

    if image_bounds is not None:
        left, top, box_width, box_height = image_bounds
        obstacles.append((left, top, left + box_width, top + box_height))

    elif layout in IMAGE_PANEL_LAYOUTS:
        image_size, image_position, _ = _image_panel_geometry(layout, video_size)
        obstacles.append((
            image_position[0],
            image_position[1],
            image_position[0] + image_size[0],
            image_position[1] + image_size[1],
        ))

    else:
        # A full-frame photo: its subject is unknown, so keep clear of the
        # middle of the frame where products are normally placed.
        obstacles.append((
            int(width * 0.22), int(height * 0.14),
            int(width * 0.78), int(height * 0.86),
        ))

    return obstacles


def scene_motion_region(
    scene: dict,
    motion_plan: dict,
    video_size: tuple[int, int],
    text_layers: list,
    large_motion_graphics: bool,
):
    """Where this scene's drawing is shown (None = nowhere safe)."""
    if not isinstance(motion_plan, dict) or not motion_plan.get("enabled"):
        return None

    show_product_image = bool(scene.get("image_filename")) and not large_motion_graphics

    return resolve_motion_region(
        motion_plan,
        video_size,
        scene_motion_obstacles(scene, video_size, text_layers, show_product_image),
    )


def create_scene_motion_overlay(
    scene: dict,
    video_size: tuple[int, int],
    video_style: str = "Modern",
    palette: dict[str, Any] | None = None,
    header_font_family: str = "Arial",
    header_text_size: int = 62,
    content_font_family: str = "Arial",
    content_text_size: int = 28,
) -> Image.Image:
    """Render only the motion-graphics layer for the editor's matching preview.

    The editor composes editable image/text controls itself. Returning a
    transparent motion-only layer prevents duplicated text/images while using
    the same Python vector renderer, animated image background, colour
    adaptation, safe-area clipping, and scene-relative timestamp as export.
    """
    duration = float(scene["duration_seconds"])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Scene duration must be positive and finite.")

    motion_plan = scene.get("motion_graphics") or {}
    if hasattr(motion_plan, "model_dump"):
        motion_plan = motion_plan.model_dump(mode="json")
    if not isinstance(motion_plan, dict) or not motion_plan.get("enabled"):
        return Image.new("RGBA", video_size, (0, 0, 0, 0))

    theme = resolve_style(video_style, palette=palette)
    background, text_layers = create_scene_layers(
        scene,
        video_size,
        video_style,
        palette,
        header_font_family,
        header_text_size,
        content_font_family,
        content_text_size,
    )
    backing_panel = text_layers[0]
    image_animation = scene.get("image_animation") or scene.get("animation", "none")
    has_custom_bounds = (
        scene.get("image_bounds") is not None
        or scene.get("text_bounds") is not None
    )
    large_motion_graphics = (
        motion_plan.get("placement", "filler") == "large"
        and scene.get("layout") in IMAGE_PANEL_LAYOUTS
    )

    preview_time = min(duration * 0.55, max(0.0, duration - 1 / 24))
    progress = min(1.0, max(0.0, preview_time / max(duration, 0.001)))
    motion_region = scene_motion_region(
        scene, motion_plan, video_size, text_layers, large_motion_graphics
    )

    # Mirror create_scene_clip's background branch so adaptive colour selection
    # samples the same image position/scale as the editor's matching video frame.
    if has_custom_bounds:
        scene_background = animate_image_layer(background, image_animation, progress)
    elif (
        scene.get("layout") in IMAGE_PANEL_LAYOUTS
        and scene.get("image_filename")
        and not large_motion_graphics
    ):
        image_size, image_position, _ = _image_panel_geometry(
            scene["layout"], video_size
        )
        image_frame = animate_image_layer(
            load_product_image(
                scene["image_filename"],
                image_size,
                fit="contain",
                background=None,
            ),
            image_animation,
            progress,
        )
        scene_background = create_palette_background(video_size, theme)
        scene_background.paste(image_frame, image_position, image_frame)
    else:
        scene_background = animate_image_layer(background, image_animation, progress)

    composed_background = Image.alpha_composite(
        scene_background.convert("RGBA"),
        backing_panel,
    )
    return render_motion_graphics(
        motion_plan,
        video_size,
        preview_time,
        background=composed_background,
        palette_accent=theme["accent"],
        scene_duration=duration,
        region=motion_region,
        font_getter=lambda size, bold=False: get_font(
            size, bold, content_font_family
        ),
    )


def create_scene_clip(
    scene: dict,
    video_size: tuple[int, int],
    video_style: str,
    previous_frame: Image.Image | None = None,
    palette: dict[str, Any] | None = None,
    header_font_family: str = "Arial",
    header_text_size: int = 62,
    content_font_family: str = "Arial",
    content_text_size: int = 28,
):
    duration = float(scene["duration_seconds"])

    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Scene duration must be positive and finite.")

    # Resolve the selected theme once. Its accent is passed to the
    # motion-graphics renderer so it can choose suitable graphic colours.
    theme = resolve_style(video_style, palette=palette)
    palette_accent = theme["accent"]

    legacy_animation = scene.get("animation", "none")
    image_animation = scene.get("image_animation") or legacy_animation
    text_animation = scene.get("text_animation", "fade")

    motion_plan = scene.get("motion_graphics") or {}
    if hasattr(motion_plan, "model_dump"):
        motion_plan = motion_plan.model_dump(mode="json")
    large_motion_graphics = (
        isinstance(motion_plan, dict)
        and motion_plan.get("enabled")
        and motion_plan.get("placement", "filler") == "large"
        and scene.get("layout") in IMAGE_PANEL_LAYOUTS
    )

    has_custom_bounds = (
        scene.get("image_bounds") is not None
        or scene.get("text_bounds") is not None
    )

    background, text_layers = create_scene_layers(
        scene,
        video_size,
        video_style,
        palette,
        header_font_family,
        header_text_size,
        content_font_family,
        content_text_size,
    )

    # First layer is the stationary backing panel.
    # Remaining layers are animated text layers.
    backing_panel = text_layers[0]
    animated_text_layers = text_layers[1:]

    # Where the drawing may really be shown on this slide, worked out once.
    motion_region = scene_motion_region(
        scene, motion_plan, video_size, text_layers, large_motion_graphics
    )

    def motion_font(size, bold=False):
        return get_font(size, bold, content_font_family)

    transition_kind = scene.get("transition", "crossfade")
    transition_duration = min(0.38, max(0.22, duration * 0.08))
    text_entrance_duration = min(0.90, max(0.65, duration * 0.18))
    stagger = min(0.20, text_entrance_duration * 0.25)

    def make_frame(t):
        p = min(1.0, max(0.0, t / max(duration, 0.001)))

        # ---------------------------------------------------------
        # 1. Prepare the animated background/product image
        # ---------------------------------------------------------
        if has_custom_bounds:
            image_frame = animate_image_layer(
                background,
                image_animation,
                p,
            )

        elif (
            scene["layout"] in IMAGE_PANEL_LAYOUTS
            and scene.get("image_filename")
            and not large_motion_graphics
        ):
            image_size, image_position, _ = _image_panel_geometry(
                scene["layout"],
                video_size,
            )

            image_frame_rgb = animate_image_layer(
                load_product_image(
                    scene["image_filename"],
                    image_size,
                    fit="contain",
                    background=None,
                ),
                image_animation,
                p,
            )

            image_frame = create_palette_background(
                video_size,
                theme,
            )

            image_frame.paste(
                image_frame_rgb,
                image_position,
                image_frame_rgb,
            )

        else:
            image_frame = animate_image_layer(
                background,
                image_animation,
                p,
            )

        image_frame = image_frame.convert("RGBA")

        # ---------------------------------------------------------
        # 2. Composite the background and backing panel
        # ---------------------------------------------------------
        composed = Image.alpha_composite(
            image_frame,
            backing_panel,
        )

        # ---------------------------------------------------------
        # 3. Render context-aware motion graphics
        #
        # Pass the actual background so the renderer can select
        # colours with sufficient contrast.
        # ---------------------------------------------------------
        motion_layer = render_motion_graphics(
            scene.get("motion_graphics"),
            video_size,
            float(t),
            background=composed,
            palette_accent=palette_accent,
            scene_duration=duration,
            region=motion_region,
            font_getter=motion_font,
        )

        composed = Image.alpha_composite(
            composed,
            motion_layer,
        )

        # ---------------------------------------------------------
        # 4. Animate and composite text above the motion graphics
        # ---------------------------------------------------------
        for layer_index, layer in enumerate(animated_text_layers):
            delay = layer_index * stagger

            local_progress = (
                t - delay
            ) / max(0.001, text_entrance_duration)

            text_frame = animate_text_layer(
                layer,
                text_animation,
                local_progress,
            )

            composed = Image.alpha_composite(
                composed,
                text_frame,
            )

        composed = composed.convert("RGB")

        # ---------------------------------------------------------
        # 5. Apply the scene transition
        # ---------------------------------------------------------
        if t < transition_duration:
            transition_progress = min(
                1.0,
                max(0.0, t / transition_duration),
            )

            if previous_frame is not None:
                composed = _transition_frame(
                    previous_frame,
                    composed,
                    transition_kind,
                    transition_progress,
                )
            else:
                black_frame = Image.new(
                    "RGB",
                    video_size,
                    (0, 0, 0),
                )

                composed = Image.blend(
                    black_frame,
                    composed,
                    transition_progress,
                )

        return np.asarray(composed)

    # =============================================================
    # Prepare the final scene frame for the next scene's transition
    # =============================================================
    if has_custom_bounds:
        final_background = animate_image_layer(
            background,
            image_animation,
            1.0,
        )

    elif (
        scene["layout"] in IMAGE_PANEL_LAYOUTS
        and scene.get("image_filename")
        and not large_motion_graphics
    ):
        image_size, image_position, _ = _image_panel_geometry(
            scene["layout"],
            video_size,
        )

        final_image_rgb = animate_image_layer(
            load_product_image(
                scene["image_filename"],
                image_size,
                fit="contain",
                background=None,
            ),
            image_animation,
            1.0,
        )

        final_background = create_palette_background(
            video_size,
            theme,
        )

        final_background.paste(
            final_image_rgb,
            image_position,
            final_image_rgb,
        )

    else:
        final_background = animate_image_layer(
            background,
            image_animation,
            1.0,
        )

    final_background = final_background.convert("RGBA")

    final_frame = Image.alpha_composite(
        final_background,
        backing_panel,
    )

    # Render the final motion-graphics frame using the same actual
    # background and palette accent as the animated video frames.
    final_motion_layer = render_motion_graphics(
        scene.get("motion_graphics"),
        video_size,
        duration,
        background=final_frame,
        palette_accent=palette_accent,
        scene_duration=duration,
        region=motion_region,
        font_getter=motion_font,
    )

    final_frame = Image.alpha_composite(
        final_frame,
        final_motion_layer,
    )

    # Add text above the motion graphics.
    for layer in animated_text_layers:
        final_frame = Image.alpha_composite(
            final_frame,
            layer,
        )

    return (
        VideoClip(
            frame_function=make_frame,
            duration=duration,
        ),
        final_frame.convert("RGB"),
    )


def render_video(storyboard: dict, aspect_ratio: str = "16:9",
                 output_filename: str = "product_video.mp4", audio_path: str | None = None,
                 expected_duration: float | None = None, video_style: str = "Modern",
                 tone: str = "Professional",
                 palette: dict[str, Any] | None = None,
                 progress_callback: Callable[[float], None] | None = None,
                 header_font_family: str = "Arial",
                 header_text_size: int = 62,
                 content_font_family: str = "Arial",
                 content_text_size: int = 28,
                 video_resolution: str = "1080p"):
    if Path(output_filename).name != output_filename or Path(output_filename).suffix.lower() != ".mp4":
        raise ValueError("Output filename must be a valid MP4 filename.")
    if aspect_ratio not in VIDEO_DIMENSIONS:
        raise ValueError("Unsupported aspect ratio.")
    if video_resolution not in VIDEO_RESOLUTION_SHORT_EDGES:
        raise ValueError("Unsupported video resolution.")
    if not 32 <= header_text_size <= 96:
        raise ValueError("Header text size must be between 32 and 96.")
    if not 16 <= content_text_size <= 64:
        raise ValueError("Content text size must be between 16 and 64.")
    if header_font_family not in FONT_FAMILY_PATHS:
        raise ValueError(f"Unsupported header font family: {header_font_family}")
    if content_font_family not in FONT_FAMILY_PATHS:
        raise ValueError(f"Unsupported content font family: {content_font_family}")
    if palette is not None:
        resolve_style(video_style, tone, palette)
    scenes = storyboard.get("scenes") or []
    if not scenes:
        raise ValueError("Storyboard contains no scenes.")

    storyboard_duration = float(storyboard["total_duration_seconds"])
    target_duration = float(expected_duration if expected_duration is not None else storyboard_duration)
    scene_total = sum(float(scene["duration_seconds"]) for scene in scenes)
    if not math.isfinite(target_duration) or target_duration <= 0:
        raise ValueError("Selected video duration must be positive and finite.")
    if abs(storyboard_duration-target_duration) > .001 or abs(scene_total-target_duration) > .001:
        raise ValueError(
            f"Pre-render timing check failed: scenes={scene_total:.3f}s, "
            f"storyboard={storyboard_duration:.3f}s, selected={target_duration:.3f}s."
        )

    video_size = get_video_dimensions(aspect_ratio, video_resolution)
    clips, final_video, audio_clip = [], None, None
    output_path = OUTPUT_DIR/output_filename
    try:
        for scene in scenes:
            filename = scene.get("image_filename")
            if not filename:
                continue
            if Path(filename).name != filename:
                raise ValueError("Invalid image filename in storyboard.")
            image_path = IMAGE_DIR/filename
            if not image_path.is_file():
                raise ValueError(f"Product image not found before rendering: {filename}")
            with Image.open(image_path) as check:
                check.verify()

        previous_frame = None
        for scene in scenes:
            clip, base_frame = create_scene_clip(
                scene,
                video_size,
                video_style,
                previous_frame=previous_frame,
                palette=palette,
                header_font_family=header_font_family,
                header_text_size=header_text_size,
                content_font_family=content_font_family,
                content_text_size=content_text_size,
            )
            clips.append(clip)
            previous_frame = base_frame
        final_video = concatenate_videoclips(clips, method="compose")
        if abs(float(final_video.duration)-target_duration) > FRAME_TOLERANCE:
            raise ValueError(
                f"Composed video duration {final_video.duration:.3f}s does not match "
                f"the selected {target_duration:.3f}s."
            )

        if audio_path:
            audio_file = Path(audio_path)
            if not audio_file.is_file():
                raise ValueError(f"Audio file not found: {audio_path}")
            audio_clip = AudioFileClip(str(audio_file))
            if float(audio_clip.duration)+.03 < target_duration:
                raise ValueError(
                    f"Mixed audio is shorter than the selected video duration "
                    f"({audio_clip.duration:.3f}s vs {target_duration:.3f}s)."
                )
            final_video = final_video.with_audio(audio_clip.subclipped(0, target_duration))

        video_logger = (
            _RenderProgressLogger(progress_callback)
            if progress_callback is not None
            else None
        )
        final_video.write_videofile(
            str(output_path), fps=FPS, codec="libx264", audio=bool(audio_path),
            audio_codec="aac" if audio_path else None, logger=video_logger,
        )

        from moviepy import VideoFileClip
        check_video = VideoFileClip(str(output_path))
        try:
            encoded_duration = float(check_video.duration)
            if abs(encoded_duration-target_duration) > FRAME_TOLERANCE:
                raise RuntimeError(
                    f"Encoded MP4 duration is {encoded_duration:.3f}s; selected duration "
                    f"was {target_duration:.3f}s (tolerance {FRAME_TOLERANCE:.3f}s)."
                )
            if (check_video.w, check_video.h) != video_size:
                raise RuntimeError(
                    f"Encoded MP4 dimensions are {check_video.w}x{check_video.h}; "
                    f"selected {video_resolution} output requires "
                    f"{video_size[0]}x{video_size[1]}."
                )
        finally:
            check_video.close()
        return str(output_path)
    except Exception:
        if output_path.exists():
            try:
                output_path.unlink()
            except OSError:
                pass
        raise
    finally:
        if final_video:
            final_video.close()
        if audio_clip:
            audio_clip.close()
        for clip in clips:
            try:
                clip.close()
            except Exception:
                pass