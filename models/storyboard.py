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
    # Marks the final CTA scene so the renderer can keep its slide CTA-only.
    is_call_to_action: bool = False


class Storyboard(BaseModel):
    product_name: str
    total_duration_seconds: float = Field(gt=0)
    scenes: list[Scene] = Field(min_length=1)
