from pydantic import BaseModel, Field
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
    # Marks the final CTA scene so the renderer can keep its slide CTA-only.
    is_call_to_action: bool = False


class Storyboard(BaseModel):
    product_name: str
    total_duration_seconds: float = Field(gt=0)
    scenes: list[Scene] = Field(min_length=1)
