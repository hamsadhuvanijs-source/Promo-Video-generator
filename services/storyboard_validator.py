from pathlib import Path
import math
from models.storyboard import SUPPORTED_LAYOUTS_BY_ASPECT_RATIO, Storyboard

BASE_DIR = Path(__file__).resolve().parent.parent
IMAGE_DIR = BASE_DIR / "assets" / "images"
MIN_SCENE_DURATION_SECONDS = 5.0
MAX_SCENE_DURATION_SECONDS = 8.0
TARGET_SCENE_DURATION_SECONDS = 6.5


def scene_count_bounds(requested_duration: float) -> tuple[int, int, int]:
    minimum_count = max(1, math.ceil(requested_duration / MAX_SCENE_DURATION_SECONDS))
    if requested_duration < 10:
        maximum_count = minimum_count
    else:
        maximum_count = max(minimum_count, math.floor(requested_duration / MIN_SCENE_DURATION_SECONDS))
    target_count = round(requested_duration / TARGET_SCENE_DURATION_SECONDS)
    target_count = min(max(target_count, minimum_count), maximum_count)
    return minimum_count, maximum_count, target_count


def validate_storyboard(
    storyboard: Storyboard,
    requested_duration: int,
    available_images: list[str],
    enforce_scene_pacing: bool = False,
    expected_aspect_ratio: str | None = None,
):
    if not storyboard.scenes:
        raise ValueError("Storyboard contains no scenes.")

    scene_duration = sum(float(scene.duration_seconds) for scene in storyboard.scenes)
    if any(not math.isfinite(float(scene.duration_seconds)) for scene in storyboard.scenes):
        raise ValueError("Storyboard contains an invalid scene duration.")
    if abs(scene_duration - requested_duration) > 0.1:
        raise ValueError(
            f"Scene durations total {scene_duration:.2f} seconds, "
            f"but requested duration is {requested_duration} seconds."
        )
    if abs(float(storyboard.total_duration_seconds) - requested_duration) > 0.1:
        raise ValueError("Storyboard duration does not match requested duration.")

    # Correct only tiny floating-point/rounding differences; never extend the selected duration.
    last_scene = storyboard.scenes[-1]
    earlier_total = sum(float(scene.duration_seconds) for scene in storyboard.scenes[:-1])
    adjusted_last_duration = round(float(requested_duration) - earlier_total, 3)
    if adjusted_last_duration <= 0:
        raise ValueError("Unable to adjust the final scene duration.")
    last_scene.duration_seconds = adjusted_last_duration
    storyboard.total_duration_seconds = float(requested_duration)

    for index, scene in enumerate(storyboard.scenes, start=1):
        if enforce_scene_pacing:
            duration = float(scene.duration_seconds)
            if duration > MAX_SCENE_DURATION_SECONDS + 0.001:
                raise ValueError(
                    f"Scene {index} exceeds the {MAX_SCENE_DURATION_SECONDS:g}-second maximum."
                )
            if requested_duration >= 10 and duration < MIN_SCENE_DURATION_SECONDS - 0.001:
                raise ValueError(
                    f"Scene {index} is shorter than the {MIN_SCENE_DURATION_SECONDS:g}-second minimum."
                )
        filename = scene.image_filename
        if filename:
            if filename not in available_images:
                raise ValueError(f"Scene {index} uses an image that was not provided.")
            if Path(filename).name != filename:
                raise ValueError("Invalid image filename in storyboard.")
            image_path = IMAGE_DIR / filename
            if not image_path.is_file():
                raise ValueError(f"Image file does not exist: {filename}")
        else:
            # Null is valid: the renderer creates a designed, image-free slide.
            scene.layout = "full_screen_overlay"

        if expected_aspect_ratio is not None:
            if expected_aspect_ratio not in SUPPORTED_LAYOUTS_BY_ASPECT_RATIO:
                raise ValueError(f"Unsupported video aspect ratio: {expected_aspect_ratio}")
            if scene.layout not in SUPPORTED_LAYOUTS_BY_ASPECT_RATIO[expected_aspect_ratio]:
                raise ValueError(
                    f"Scene {index} layout is not supported for {expected_aspect_ratio} video."
                )

        points = [str(point).strip() for point in (scene.points or []) if point is not None and str(point).strip()]
        if not points:
            # Never leave a zero-point scene. Prefer the scene's supplied caption when it
            # contains useful context; otherwise use the supplied product name as a
            # neutral fallback rather than inventing a feature or benefit.
            caption = (scene.caption or "").strip()
            title = (scene.title or "").strip()
            fallback = caption if caption and caption.casefold() != title.casefold() else storyboard.product_name
            points = [str(fallback or "Product").strip()]
        limit = 4 if not filename else 3
        scene.points = points[:limit]

        if not scene.title or not scene.title.strip():
            scene.title = storyboard.product_name
        if not scene.caption or not scene.caption.strip():
            scene.caption = storyboard.product_name
        if not scene.narration or not scene.narration.strip():
            scene.narration = scene.caption
        if scene.text_animation == "none":
            scene.text_animation = "fade"

    return {
        "valid": True,
        "scene_count": len(storyboard.scenes),
        "image_free_scene_count": sum(1 for scene in storyboard.scenes if not scene.image_filename),
        "total_duration": float(storyboard.total_duration_seconds),
        "message": "Storyboard validation successful!",
    }
