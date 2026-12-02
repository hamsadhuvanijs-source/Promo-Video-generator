from pathlib import Path
from typing import Any
import uuid
import time
from threading import Lock

from fastapi import FastAPI, UploadFile, File, Header, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError
from moviepy import AudioFileClip

from models.product import ProductInput
from models.storyboard import Storyboard
from services.asset_manager import IMAGE_DIR, save_uploaded_image, download_image, process_image
from services.audio_generator import generate_voiceover, mix_audio_tracks
from services.scene_generator import generate_scenes
from services.storyboard_validator import validate_storyboard
from services.video_renderer import get_video_dimensions, render_video, resolve_palette, resolve_style
from services.history_manager import get_history, get_history_entry, rename_history_entry, save_history_entry

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "outputs"
MUSIC_DIR = BASE_DIR / "assets" / "music"
MUSIC_UPLOAD_DIR = MUSIC_DIR / "uploads"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
MUSIC_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_AUDIO_SIZE = 50 * 1024 * 1024
ALLOWED_AUDIO_SUFFIXES = {".mp3", ".wav", ".m4a", ".aac", ".ogg"}
_generation_progress: dict[str, dict] = {}
_generation_progress_lock = Lock()

class RenameVideoRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)


class ApprovedVideoRequest(BaseModel):
    product: ProductInput
    storyboard: Storyboard
    palette: dict[str, Any]


class EditHistoryVideoRequest(BaseModel):
    product: ProductInput
    storyboard: Storyboard
    palette: dict[str, Any]


app = FastAPI(
    title="Product Video Generator",
    description="Generate promotional product videos from product information",
    version="1.2.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def home():
    return {"message": "Product Video Generator API is running!"}


@app.post("/upload-images")
async def upload_images(files: list[UploadFile] = File(...)):
    uploaded_images = []
    for file in files:
        content = await file.read()
        try:
            uploaded_images.append(save_uploaded_image(content))
        except ValueError as error:
            raise HTTPException(status_code=400, detail=f"{file.filename}: {error}")
        finally:
            await file.close()
    return {
        "status": "success",
        "message": "Images uploaded successfully!",
        "uploaded_images": uploaded_images,
    }


@app.post("/upload-audio")
async def upload_background_audio(file: UploadFile = File(...)):
    filename = None
    try:
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in ALLOWED_AUDIO_SUFFIXES:
            raise HTTPException(
                status_code=400,
                detail="Audio must be an MP3, WAV, M4A, AAC, or OGG file.",
            )
        content = await file.read(MAX_AUDIO_SIZE + 1)
        if not content:
            raise HTTPException(status_code=400, detail="Audio file is empty.")
        if len(content) > MAX_AUDIO_SIZE:
            raise HTTPException(status_code=400, detail="Audio file cannot exceed 50 MB.")

        filename = f"{uuid.uuid4().hex}{suffix}"
        audio_path = MUSIC_UPLOAD_DIR / filename
        audio_path.write_bytes(content)
        clip = None
        try:
            clip = AudioFileClip(str(audio_path))
            if clip.duration is None or clip.duration <= 0:
                raise ValueError("Audio file contains no playable audio.")
        except Exception as error:
            raise HTTPException(status_code=400, detail="The uploaded file is not valid playable audio.") from error
        finally:
            if clip is not None:
                clip.close()

        return {
            "status": "success",
            "message": "Background audio uploaded successfully.",
            "audio": {"filename": filename, "display_name": file.filename},
        }
    except HTTPException:
        if filename:
            (MUSIC_UPLOAD_DIR / filename).unlink(missing_ok=True)
        raise
    finally:
        await file.close()


@app.post("/download-image")
def download_product_image(image_url: str):
    try:
        result = download_image(image_url)
        return {"status": "success", "message": "Image downloaded successfully!", "image": result}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.post("/process-image")
def prepare_product_image(filename: str, aspect_ratio: str = "16:9", fit_mode: str = "contain"):
    try:
        result = process_image(filename, aspect_ratio, fit_mode)
        return {"status": "success", "message": "Image processed successfully!", "processed_image": result}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


def collect_product_images(product: ProductInput) -> list[str]:
    """Resolve remote image URLs, merge uploaded filenames and preserve order."""
    available_images = list(product.image_files)
    for filename in available_images:
        if not filename or Path(filename).name != filename:
            raise ValueError("Invalid uploaded image filename.")
    for image_url in product.image_urls:
        result = download_image(str(image_url))
        available_images.append(result["filename"])
    available_images = list(dict.fromkeys(available_images))
    if not available_images:
        raise ValueError("At least one product image is required.")
    return available_images


def _storyboard_dict(storyboard):
    return storyboard.model_dump() if hasattr(storyboard, "model_dump") else storyboard


def _validate_generation_id(generation_id: str | None) -> str | None:
    if generation_id is None:
        return None
    try:
        return uuid.UUID(generation_id).hex
    except (ValueError, AttributeError) as error:
        raise ValueError("Invalid generation ID.") from error


def _set_generation_progress(
    generation_id: str | None,
    progress: int,
    stage: str,
    status: str = "running",
    error: str | None = None,
):
    if generation_id is None:
        return
    now = time.time()
    with _generation_progress_lock:
        expired = [
            key for key, value in _generation_progress.items()
            if now - value["updated_at"] > 3600
        ]
        for key in expired:
            del _generation_progress[key]
        _generation_progress[generation_id] = {
            "generation_id": generation_id,
            "progress": max(0, min(100, int(progress))),
            "stage": stage,
            "status": status,
            "error": error,
            "updated_at": now,
        }


def _get_generation_progress(generation_id: str) -> dict | None:
    now = time.time()
    with _generation_progress_lock:
        progress = _generation_progress.get(generation_id)
        if progress is None:
            return None
        if now - progress["updated_at"] > 3600:
            del _generation_progress[generation_id]
            return None
        return {key: value for key, value in progress.items() if key != "updated_at"}


@app.get("/generation-progress/{generation_id}")
def get_generation_progress(generation_id: str):
    try:
        validated_id = _validate_generation_id(generation_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    progress = _get_generation_progress(validated_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Generation progress not found.")
    return progress


@app.get("/style-palette")
def get_style_palette(style: str = "Modern", tone: str = "Professional"):
    try:
        return {"status": "success", "palette": resolve_palette(style, tone)}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.post("/generate-storyboard")
def create_storyboard(
    product: ProductInput,
    generation_id: str | None = Header(default=None, alias="X-Generation-ID"),
):
    try:
        generation_id = _validate_generation_id(generation_id)
        _set_generation_progress(generation_id, 25, "Checking product images")
        images = collect_product_images(product)
        _set_generation_progress(generation_id, 30, "Generating storyboard")
        storyboard = generate_scenes(product, images)
        _set_generation_progress(
            generation_id,
            100,
            "Storyboard ready for review",
            status="completed",
        )
        return {
            "status": "success",
            "message": "Storyboard generated successfully!",
            "storyboard": _storyboard_dict(storyboard),
        }
    except ValueError as error:
        _set_generation_progress(generation_id, 0, "Storyboard generation failed", "failed", str(error))
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        _set_generation_progress(generation_id, 0, "Storyboard generation failed", "failed", str(error))
        print("Storyboard generation error:", error)
        raise HTTPException(status_code=500, detail=str(error))


def _resolve_music_path(product: ProductInput) -> str | None:
    if not product.background_music:
        return None
    if product.background_music_filename:
        filename = product.background_music_filename
        if Path(filename).name != filename or Path(filename).suffix.lower() not in ALLOWED_AUDIO_SUFFIXES:
            raise ValueError("Invalid uploaded background audio filename.")
        music_file = MUSIC_UPLOAD_DIR / filename
        if not music_file.is_file() or music_file.resolve().parent != MUSIC_UPLOAD_DIR.resolve():
            raise ValueError("Uploaded background audio was not found.")
        return str(music_file)

    music_file = MUSIC_DIR / "background_music.mp3"
    if not music_file.is_file():
        raise ValueError(
            "Background music is enabled, but "
            "assets/music/background_music.mp3 was not found."
        )
    return str(music_file)


async def _render_and_save_video(
    product: ProductInput,
    storyboard: dict,
    available_images: list[str],
    palette: dict[str, Any] | None = None,
    generation_id: str | None = None,
):
    unique_id = uuid.uuid4().hex
    selected_duration = float(product.video_duration_seconds)
    storyboard_duration = float(storyboard["total_duration_seconds"])
    scene_duration = sum(float(scene["duration_seconds"]) for scene in storyboard["scenes"])
    if abs(storyboard_duration - selected_duration) > .001 or abs(scene_duration - selected_duration) > .001:
        raise ValueError(
            "Pre-render storyboard timing check failed. The selected duration "
            "has not been changed."
        )
    palette = palette if palette is not None else resolve_palette(product.video_style, product.tone)
    resolve_style(product.video_style, product.tone, palette)

    _set_generation_progress(generation_id, 5, "Checking background audio")
    music_path = _resolve_music_path(product)
    voiceover_path = None
    audio_path = None
    if product.voiceover:
        _set_generation_progress(generation_id, 8, "Generating voiceover")

        def update_voiceover_progress(completed: int, total: int):
            progress = 8 + round(20 * completed / max(1, total))
            _set_generation_progress(
                generation_id,
                progress,
                f"Generating voiceover ({completed}/{total} scenes)",
            )

        voiceover_path = await generate_voiceover(
            storyboard,
            output_filename=f"voiceover_{unique_id}.mp3",
            tone=product.tone,
            progress_callback=update_voiceover_progress,
        )

    if voiceover_path or music_path:
        _set_generation_progress(generation_id, 30, "Mixing audio")
        audio_path = await run_in_threadpool(
            mix_audio_tracks,
            voiceover_path=voiceover_path,
            music_path=music_path,
            total_duration=selected_duration,
            output_filename=f"final_audio_{unique_id}.wav",
        )

    if abs(sum(float(scene["duration_seconds"]) for scene in storyboard["scenes"]) - selected_duration) > .001:
        raise ValueError("Storyboard timing changed before rendering; rendering was stopped.")

    _set_generation_progress(generation_id, 35, "Preparing video render")
    print("All pre-render checks passed. Rendering final video...")
    video_filename = f"product_video_{unique_id}.mp4"
    def update_render_progress(fraction: float):
        progress = 35 + round(63 * max(0.0, min(1.0, fraction)))
        _set_generation_progress(
            generation_id,
            progress,
            "Rendering video",
        )

    video_path = await run_in_threadpool(
        render_video,
        storyboard=storyboard,
        aspect_ratio=product.aspect_ratio,
        video_resolution=product.video_resolution,
        output_filename=video_filename,
        audio_path=audio_path,
        expected_duration=selected_duration,
        video_style=product.video_style,
        tone=product.tone,
        palette=palette,
        progress_callback=update_render_progress if generation_id else None,
        header_font_family=product.header_font_family,
        header_text_size=product.header_text_size,
        content_font_family=product.content_font_family,
        content_text_size=product.content_text_size,
    )
    _set_generation_progress(generation_id, 99, "Saving video to history")
    print("Video generation completed:", video_path)

    history_input = product.model_dump(mode="json")
    history_input["image_files"] = available_images
    if palette is not None:
        history_input["palette"] = palette
    history_entry = save_history_entry(
        product_data=history_input,
        video_filename=video_filename,
        storyboard=storyboard,
    )
    video_dimensions = get_video_dimensions(product.aspect_ratio, product.video_resolution)
    _set_generation_progress(
        generation_id,
        100,
        "Video generation complete",
        status="completed",
    )
    return {
        "status": "success",
        "message": "Product video generated successfully!",
        "product_name": product.product_name,
        "video": {
            "filename": video_filename,
            "download_url": f"/videos/{video_filename}",
            "duration_seconds": product.video_duration_seconds,
            "aspect_ratio": product.aspect_ratio,
            "resolution": product.video_resolution,
            "width": video_dimensions[0],
            "height": video_dimensions[1],
        },
        "storyboard": storyboard,
        "history_id": history_entry["id"],
    }


@app.post("/generate-video")
async def generate_video(
    product: ProductInput,
    generation_id: str | None = Header(default=None, alias="X-Generation-ID"),
):
    try:
        generation_id = _validate_generation_id(generation_id)
        _set_generation_progress(generation_id, 2, "Starting video generation")
        selected_duration = float(product.video_duration_seconds)
        print(
            f"Starting video generation: {product.product_name} | "
            f"{selected_duration:.0f}s | style={product.video_style!r} | tone={product.tone!r}"
        )

        # 1. Resolve and validate all image references.
        available_images = collect_product_images(product)

        # 2. Gemini creates a style- and tone-aware storyboard at the selected duration.
        print("Generating and validating storyboard...")
        storyboard = _storyboard_dict(generate_scenes(product, available_images))
        return await _render_and_save_video(
            product,
            storyboard,
            available_images,
            generation_id=generation_id,
        )
    except ValueError as error:
        _set_generation_progress(generation_id, 0, "Video generation failed", "failed", str(error))
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        _set_generation_progress(generation_id, 0, "Video generation failed", "failed", str(error))
        print("Video generation error:", error)
        raise HTTPException(status_code=500, detail=str(error))


@app.post("/generate-approved-video")
async def generate_approved_video(
    request: ApprovedVideoRequest,
    generation_id: str | None = Header(default=None, alias="X-Generation-ID"),
):
    try:
        generation_id = _validate_generation_id(generation_id)
        _set_generation_progress(generation_id, 2, "Checking approved storyboard")
        product = request.product
        available_images = collect_product_images(product)
        storyboard = request.storyboard.model_dump()
        validate_storyboard(
            storyboard=request.storyboard,
            requested_duration=product.video_duration_seconds,
            available_images=available_images,
            enforce_scene_pacing=True,
            expected_aspect_ratio=product.aspect_ratio,
        )
        storyboard = request.storyboard.model_dump()
        result = await _render_and_save_video(
            product,
            storyboard,
            available_images,
            palette=request.palette,
            generation_id=generation_id,
        )
        result["message"] = "Approved product video generated successfully!"
        return result
    except ValueError as error:
        _set_generation_progress(generation_id, 0, "Video generation failed", "failed", str(error))
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        _set_generation_progress(generation_id, 0, "Video generation failed", "failed", str(error))
        print("Approved video generation error:", error)
        raise HTTPException(status_code=500, detail=str(error))


@app.post("/history/{entry_id}/edit")
async def create_edited_history_video(
    entry_id: str,
    request: EditHistoryVideoRequest,
    generation_id: str | None = Header(default=None, alias="X-Generation-ID"),
):
    try:
        generation_id = _validate_generation_id(generation_id)
        _set_generation_progress(generation_id, 2, "Checking edited storyboard")
        entry = get_history_entry(entry_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="History entry not found.")
        if entry["input_data"].get("legacy") or not entry.get("storyboard"):
            raise HTTPException(
                status_code=400,
                detail="This video does not have saved storyboard data to edit.",
            )
        if not (OUTPUT_DIR / entry["video_filename"]).is_file():
            raise HTTPException(status_code=404, detail="Video file not found.")

        try:
            saved_product = ProductInput.model_validate(entry["input_data"])
        except ValidationError as error:
            raise HTTPException(
                status_code=400,
                detail="The saved product settings are incomplete, so this video cannot be edited.",
            ) from error

        product = saved_product.model_copy(update={
            "header_font_family": request.product.header_font_family,
            "header_text_size": request.product.header_text_size,
            "content_font_family": request.product.content_font_family,
            "content_text_size": request.product.content_text_size,
            "video_resolution": request.product.video_resolution,
        })
        # History already contains the resolved filenames; don't download source URLs again.
        product = product.model_copy(update={"image_urls": []})
        available_images = collect_product_images(product)
        validate_storyboard(
            storyboard=request.storyboard,
            requested_duration=product.video_duration_seconds,
            available_images=available_images,
        )
        result = await _render_and_save_video(
            product,
            request.storyboard.model_dump(),
            available_images,
            palette=request.palette,
            generation_id=generation_id,
        )
        result["message"] = "Edited video created successfully. The original video is still in History."
        return result
    except HTTPException as error:
        _set_generation_progress(
            generation_id,
            0,
            "Video edit failed",
            "failed",
            str(error.detail),
        )
        raise
    except ValueError as error:
        _set_generation_progress(generation_id, 0, "Video edit failed", "failed", str(error))
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        _set_generation_progress(generation_id, 0, "Video edit failed", "failed", str(error))
        print("Edited video generation error:", error)
        raise HTTPException(status_code=500, detail=str(error))


@app.get("/history")
def list_video_history():
    """Return saved videos with their original generation inputs."""
    entries = []
    for entry in get_history():
        video_path = OUTPUT_DIR / entry["video_filename"]
        if video_path.is_file():
            entries.append(entry)
    return {"status": "success", "history": entries}


@app.get("/images/{filename}")
def get_uploaded_image(filename: str):
    if Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid image filename.")
    image_path = IMAGE_DIR / filename
    if image_path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"} or not image_path.is_file():
        raise HTTPException(status_code=404, detail="Image not found.")
    return FileResponse(path=str(image_path))


@app.patch("/history/{entry_id}")
def rename_video_history(entry_id: str, request: RenameVideoRequest):
    try:
        entry = rename_history_entry(entry_id, request.display_name)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    if entry is None:
        raise HTTPException(status_code=404, detail="History entry not found.")
    if not (OUTPUT_DIR / entry["video_filename"]).is_file():
        raise HTTPException(status_code=404, detail="Video file not found.")
    return {"status": "success", "history": entry}


@app.get("/videos/{filename}")
def download_video(filename: str):
    if Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    video_path = OUTPUT_DIR / filename
    if not video_path.is_file() or video_path.suffix.lower() != ".mp4":
        raise HTTPException(status_code=404, detail="Video not found.")
    return FileResponse(path=str(video_path), media_type="video/mp4", filename=filename)


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
    schemas = schema.get("components", {}).get("schemas", {})
    for upload_name, field_name in (
        ("Body_upload_images_upload_images_post", "files"),
        ("Body_upload_background_audio_upload_audio_post", "file"),
    ):
        if upload_name in schemas:
            file_schema = schemas[upload_name]["properties"][field_name]
            if field_name == "files":
                file_schema = file_schema["items"]
            file_schema.pop("contentMediaType", None)
            file_schema["format"] = "binary"
    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = custom_openapi
