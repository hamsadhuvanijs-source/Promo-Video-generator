from pydantic import BaseModel, Field, model_validator
from typing import Literal


Layout = Literal[
    "full_screen_overlay",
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
]

SUPPORTED_LAYOUTS_BY_ASPECT_RATIO = {
    "1:1": (
        "full_screen_overlay",
        "square_stack",
        "square_split_left",
        "square_split_right",
        "square_split_cards",
    ),
    "16:9": (
        "full_screen_overlay",
        "landscape_split_left",
        "landscape_split_right",
        "landscape_image_banner",
        "landscape_split_cards",
    ),
    "9:16": (
        "full_screen_overlay",
        "portrait_stack",
        "portrait_split_cards",
        "portrait_image_text_rows",
    ),
}


class FrameBounds(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def keep_bounds_inside_frame(self):
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError("Frame element bounds must stay inside the frame.")
        return self


class GraphicPoint(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class MotionKeyframe(BaseModel):
    """A normalized animation keyframe; time is relative to the element's own duration."""
    time: float = Field(ge=0, le=1)
    x: float | None = Field(default=None, ge=0, le=1)
    y: float | None = Field(default=None, ge=0, le=1)
    scale: float = Field(default=1.0, ge=0.1, le=4.0)
    rotation: float = Field(default=0.0, ge=-3600, le=3600)
    opacity: int | None = Field(default=None, ge=0, le=255)
    easing: Literal["linear", "ease_in", "ease_out", "ease_in_out"] = "ease_in_out"


class MotionGraphicElement(BaseModel):
    type: Literal[
        "line", "polyline", "circle", "ring", "rectangle", "arrow", "dot",
        "network_topology", "sound_wave", "data_flow", "process_flow",
        "metric_gauge", "radial_diagram", "timeline", "animated_chart",
        "comparison_visual", "interface_mockup", "exploded_product_view"
    ]
    meaning: str = ""
    points: list[GraphicPoint] = Field(default_factory=list, max_length=20)
    center: GraphicPoint | None = None
    radius: float = Field(default=0.02, gt=0, le=0.5)
    color: str = Field(default="#FFD43B", pattern=r"^#[0-9A-Fa-f]{6}$")
    width: float = Field(default=0.003, gt=0, le=0.05)
    delay_seconds: float = Field(default=0, ge=0, le=30)
    duration_seconds: float = Field(default=1, gt=0, le=10)
    animation: Literal["draw", "pulse", "fade", "move"] = "draw"
    opacity: int = Field(default=220, ge=0, le=255)
    keyframes: list[MotionKeyframe] = Field(default_factory=list, max_length=12)
    # Component-specific values are intentionally simple JSON data, never executable code.
    config: dict = Field(default_factory=dict)


# Colour roles let the renderer pick colours that fit the real background,
# the slide palette and the user's animation colour, instead of fixed hex values.
MotionRole = Literal["accent", "highlight", "surface", "surface_alt", "text", "muted"]


class MotionDrawingElement(BaseModel):
    """One vector object drawn by the LLM as part of a specific animation frame."""
    id: str = Field(min_length=1, max_length=48, pattern=r"^[a-zA-Z0-9_-]+$")
    kind: Literal[
        "line", "polyline", "arrow", "polygon",
        "rect", "rounded_rect", "ellipse", "arc", "text"
    ]
    bounds: FrameBounds | None = None
    points: list[GraphicPoint] = Field(default_factory=list, max_length=24)
    text: str = Field(default="", max_length=120)
    stroke: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    fill: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    # Preferred over hex: resolved against the real background at render time.
    stroke_role: MotionRole | None = None
    fill_role: MotionRole | None = None
    # Angles (degrees, 0 = right, clockwise) for kind="arc".
    start_angle: float = Field(default=200, ge=-720, le=720)
    end_angle: float = Field(default=340, ge=-720, le=720)
    stroke_width: float = Field(default=0.0025, ge=0, le=0.02)
    font_size: float = Field(default=0.022, gt=0, le=0.08)
    corner_radius: float = Field(default=0.008, ge=0, le=0.05)
    opacity: int = Field(default=255, ge=0, le=255)
    bold: bool = False
    align: Literal["left", "center", "right"] = "center"
    # Only for static_elements: when (0 = start, 1 = end of the build-up) the
    # object fades in, so a drawing can be constructed piece by piece.
    appear_at: float = Field(default=0, ge=0, le=1)

    @model_validator(mode="after")
    def validate_drawing_geometry(self):
        if self.kind in {"line", "polyline", "arrow"} and len(self.points) < 2:
            raise ValueError(f"{self.kind} requires at least two points.")
        if self.kind == "polygon" and len(self.points) < 3:
            raise ValueError("polygon requires at least three points.")
        if self.kind in {"rect", "rounded_rect", "ellipse", "arc", "text"} and self.bounds is None:
            raise ValueError(f"{self.kind} requires bounds.")
        if self.kind == "text" and not self.text.strip():
            raise ValueError("text drawing elements must contain visible text.")
        return self


class MotionDrawingFrame(BaseModel):
    """A complete LLM-authored vector drawing at one normalized point in time."""
    time: float = Field(ge=0, le=1)
    elements: list[MotionDrawingElement] = Field(min_length=1, max_length=24)


class MotionGraphicsPlan(BaseModel):
    enabled: bool = False
    reason: str = ""
    placement: Literal["large", "filler"] = "filler"
    safe_area: FrameBounds | None = None
    # Legacy element plans remain supported so previously saved storyboards still render.
    elements: list[MotionGraphicElement] = Field(default_factory=list, max_length=8)
    # New plans contain complete LLM-authored drawings at multiple points in time.
    frames: list[MotionDrawingFrame] = Field(default_factory=list, max_length=8)
    # Parts of the drawing that do not move are declared once here (each with
    # its own appear_at); the frames then only list the objects that move or
    # change. This allows detailed drawings without repeating every part.
    static_elements: list[MotionDrawingElement] = Field(default_factory=list, max_length=60)
    duration_seconds: float = Field(default=0, ge=0, le=30)
    # What the drawing depicts (subject, named components, action, outcome),
    # written by the LLM before it draws. Kept for review and re-generation.
    concept: dict = Field(default_factory=dict)
    # The user's chosen animation colour (None = derive from the palette).
    accent_color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")

    @model_validator(mode="after")
    def validate_elements(self):
        if self.enabled and not (self.elements or self.frames or self.static_elements):
            raise ValueError("Enabled motion graphics must contain drawings or animation elements.")
        if self.enabled and self.safe_area is None:
            raise ValueError("Enabled motion graphics must declare a safe area.")
        if self.enabled and self.frames and self.duration_seconds <= 0:
            raise ValueError("Frame-by-frame animations must declare a positive duration.")
        if not self.enabled and (self.elements or self.frames or self.static_elements):
            raise ValueError("Disabled motion graphics cannot contain elements or frames.")
        return self


class FrameCrop(BaseModel):
    x: float = Field(default=0, ge=0, le=1)
    y: float = Field(default=0, ge=0, le=1)
    width: float = Field(default=1, gt=0, le=1)
    height: float = Field(default=1, gt=0, le=1)

    @model_validator(mode="before")
    @classmethod
    def convert_legacy_crop(cls, value):
        if not isinstance(value, dict) or "zoom" not in value or "width" in value:
            return value
        zoom = float(value["zoom"])
        center_x = float(value.get("x", 0))
        center_y = float(value.get("y", 0))
        if not 1 <= zoom <= 4 or not -1 <= center_x <= 1 or not -1 <= center_y <= 1:
            raise ValueError("Invalid legacy frame crop.")
        width = 1 / zoom
        return {
            "x": (1 - width) * (center_x + 1) / 2,
            "y": (1 - width) * (center_y + 1) / 2,
            "width": width,
            "height": width,
        }

    @model_validator(mode="after")
    def keep_crop_inside_image(self):
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError("Frame crop must stay inside the image.")
        return self


class Scene(BaseModel):
    duration_seconds: float = Field(gt=0)
    image_filename: str | None = None
    layout: Layout
    title: str
    caption: str
    # The validator ensures every final scene has at least one non-empty point.
    # Keeping the schema tolerant lets the backend repair an omitted Gemini points array.
    points: list[str] = Field(default_factory=list, max_length=4)
    text_position: Literal["top_left", "top_right", "center", "bottom_left", "bottom_right"]
    animation: Literal["fade", "zoom_in", "zoom_out", "slide_left", "slide_right", "pop", "none"]
    image_animation: Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "none"] | None = None
    text_animation: Literal["fade", "rise", "slide_left", "slide_right", "pop", "none"] = "fade"
    transition: Literal["crossfade", "slide_left", "slide_right", "slide_up", "slide_down", "wipe_left", "wipe_right", "zoom"] = "crossfade"
    narration: str
    image_bounds: FrameBounds | None = None
    image_stretch: bool = False
    text_bounds: FrameBounds | None = None
    image_crop: FrameCrop | None = None
    motion_graphics: MotionGraphicsPlan | None = None
    # Marks the final CTA scene so the renderer can keep its slide CTA-only.
    is_call_to_action: bool = False


class Storyboard(BaseModel):
    product_name: str
    total_duration_seconds: float = Field(gt=0)
    scenes: list[Scene] = Field(min_length=1)