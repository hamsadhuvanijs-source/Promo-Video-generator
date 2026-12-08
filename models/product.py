
from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator
from typing import Optional, Literal

FontFamily = Literal[
    "Arial",
    "Calibri",
    "Cambria",
    "Candara",
    "Comic Sans MS",
    "Consolas",
    "Constantia",
    "Corbel",
    "Courier New",
    "Franklin Gothic Medium",
    "Georgia",
    "Impact",
    "Segoe UI",
    "Times New Roman",
    "Verdana",
]


class ProductInput(BaseModel):

    # Basic product information
    product_name: str
    description: str = ""
    features: list[str] = Field(default_factory=list)
    product_url: Optional[str] = None
    research_sources: list[dict] = Field(default_factory=list)
    research_warnings: list[str] = Field(default_factory=list)
    validated_claims: list[dict] = Field(default_factory=list)
    content_validation: dict = Field(default_factory=dict)
    scraped_image_urls: list[HttpUrl] = Field(default_factory=list)
    image_research_sources: list[dict] = Field(default_factory=list)

    # Optional information
    target_audience: Optional[str] = None

    # Video configuration
    video_duration_seconds: int = Field(
        default=20,
        ge=5,
        le=240
    )

    video_style: str = "Modern"
    header_font_family: FontFamily = "Arial"
    header_text_size: int = Field(default=62, ge=32, le=96)
    content_font_family: FontFamily = "Arial"
    content_text_size: int = Field(default=28, ge=16, le=64)
    font_family: FontFamily | None = None
    text_size: int | None = Field(default=None, ge=32, le=96)
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = "16:9"
    video_resolution: Literal["480p", "720p", "1080p", "1440p", "2160p"] = "1080p"
    tone: str = "Professional"
    # "auto" follows the generated video palette; otherwise use a user-selected hex colour.
    animation_color: str = Field(default="auto", pattern=r"^(auto|#[0-9A-Fa-f]{6})$")
    call_to_action: str = "Discover more"

    # Product images
    image_urls: list[HttpUrl] = Field(default_factory=list)
    image_files: list[str] = Field(default_factory=list)

    # Audio settings
    background_music: bool = True
    background_music_filename: str | None = None
    voiceover: bool = True

    @model_validator(mode="before")
    @classmethod
    def preserve_legacy_typography_settings(cls, value):
        if not isinstance(value, dict):
            return value

        normalized = value.copy()
        legacy_font = normalized.get("font_family")
        if legacy_font is not None:
            normalized.setdefault("header_font_family", legacy_font)
            normalized.setdefault("content_font_family", legacy_font)

        legacy_size = normalized.get("text_size")
        if legacy_size is not None:
            normalized.setdefault("header_text_size", legacy_size)
            normalized.setdefault(
                "content_text_size",
                max(16, min(64, round(legacy_size * 28 / 62))),
            )
        return normalized

    @field_validator("product_name", "description", "call_to_action")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("product_name")
    @classmethod
    def reject_empty_product_name(cls, value: str) -> str:
        if not value:
            raise ValueError("Product name cannot be empty.")
        return value

    @field_validator("product_url")
    @classmethod
    def clean_product_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def require_description_or_url(self):
        if not self.description and not self.product_url:
            raise ValueError("Provide a product description or a product URL.")
        return self

    @field_validator("features")
    @classmethod
    def clean_features(cls, value: list[str]) -> list[str]:
        return [feature.strip() for feature in value if feature and feature.strip()]

    @field_validator("target_audience")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None
