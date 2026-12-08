from pathlib import Path, PurePosixPath
from typing import Any
import asyncio
import json
import re
import uuid
import time
import io
import hashlib
import zipfile
from threading import Lock

from fastapi import FastAPI, UploadFile, File, Form, Header, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, ValidationError
from moviepy import AudioFileClip

from models.product import ProductInput
from models.storyboard import Storyboard, Scene
from services.asset_manager import IMAGE_DIR, save_uploaded_image, download_image, process_image
from services.audio_generator import generate_voiceover, mix_audio_tracks
from services.llm_manager import track_token_usage, calculate_usage_cost
from services.scene_generator import generate_scenes, normalize_scene_durations
from services.product_research import research_product
from services.product_validation import validate_product_research
from services.storyboard_validator import validate_storyboard
from services.video_renderer import get_video_dimensions, render_video, create_scene_clip, create_scene_motion_overlay, resolve_palette, resolve_style
from services.history_manager import get_history, get_history_entry, rename_history_entry, save_history_entry
from services.batch_manager import create_batch, get_batch, get_batch_product, list_batches, update_batch_product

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
_batch_tasks: set[asyncio.Task] = set()
MAX_BATCH_PRODUCTS = 100
MAX_ZIP_UPLOAD_SIZE = 250 * 1024 * 1024
MAX_ZIP_UNCOMPRESSED_SIZE = 500 * 1024 * 1024
MAX_ZIP_IMAGE_COUNT = 2000

class RenameVideoRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)


class ApprovedVideoRequest(BaseModel):
    product: ProductInput
    storyboard: Storyboard
    palette: dict[str, Any]
    token_usage: dict[str, Any] = Field(default_factory=dict)


class EditHistoryVideoRequest(BaseModel):
    product: ProductInput
    storyboard: Storyboard
    palette: dict[str, Any]


class ScenePreviewRequest(BaseModel):
    scene: Scene
    aspect_ratio: str = "16:9"
    video_resolution: str = "720p"
    video_style: str = "Modern"
    palette: dict[str, Any] | None = None
    header_font_family: str = "Arial"
    header_text_size: int = Field(default=62, ge=32, le=96)
    content_font_family: str = "Arial"
    content_text_size: int = Field(default=28, ge=16, le=64)


app = FastAPI(
    title="Product Video Generator",
    description="Generate promotional product videos from product information",
    version="1.2.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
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


def _image_dhash(image) -> int:
    """Compact perceptual hash used to identify resized/recompressed duplicates."""
    from PIL import ImageOps
    gray = ImageOps.grayscale(image).resize((9, 8))
    pixels = list(gray.getdata())
    value = 0
    for row in range(8):
        for col in range(8):
            left = pixels[row * 9 + col]
            right = pixels[row * 9 + col + 1]
            value = (value << 1) | int(left > right)
    return value


def _hamming_distance(left: int, right: int) -> int:
    return (left ^ right).bit_count()


def collect_product_images(product: ProductInput) -> list[str]:
    """Resolve user images and conservatively filter scraped images for quality and duplicates."""
    from PIL import Image, ImageFilter, ImageStat

    available_images = list(product.image_files or [])
    # Explicitly supplied image URLs retain strict behaviour for backwards compatibility.
    for image_url in product.image_urls or []:
        result = download_image(str(image_url))
        filename = result.get("filename") if isinstance(result, dict) else None
        if not filename:
            raise ValueError("The downloaded product image has no valid filename.")
        available_images.append(filename)

    # Publicly discovered images are optional. Reject tiny/low-detail images and
    # both byte-identical and visually near-identical copies before adding them.
    seen_hashes: set[str] = set()
    seen_visual_hashes: list[int] = []
    for image_url in (product.scraped_image_urls or [])[:20]:
        filename = None
        try:
            result = download_image(str(image_url))
            filename = result.get("filename") if isinstance(result, dict) else None
            if not filename:
                continue
            image_path = IMAGE_DIR / filename
            raw = image_path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest in seen_hashes:
                image_path.unlink(missing_ok=True)
                continue
            with Image.open(image_path) as candidate:
                candidate = candidate.convert("RGB")
                width, height = candidate.size
                if min(width, height) < 240 or width * height < 100_000:
                    image_path.unlink(missing_ok=True)
                    continue
                # Very low edge detail commonly indicates a tiny/blurred thumbnail.
                edge_stats = ImageStat.Stat(candidate.filter(ImageFilter.FIND_EDGES).convert("L"))
                if edge_stats.stddev[0] < 3.0:
                    image_path.unlink(missing_ok=True)
                    continue
                visual_hash = _image_dhash(candidate)
            if any(_hamming_distance(visual_hash, prior) <= 5 for prior in seen_visual_hashes):
                image_path.unlink(missing_ok=True)
                continue
            seen_hashes.add(digest)
            seen_visual_hashes.append(visual_hash)
            available_images.append(filename)
        except Exception as error:
            if filename:
                (IMAGE_DIR / filename).unlink(missing_ok=True)
            print(f"Skipping unavailable or unsuitable scraped product image: {str(error)[:180]}")

    # Preserve upload order while avoiding repeated references to the same file.
    available_images = list(dict.fromkeys(available_images))
    for filename in available_images:
        if not isinstance(filename, str) or not filename or Path(filename).name != filename:
            raise ValueError("Invalid uploaded image filename.")
        if Path(filename).suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
            raise ValueError(f"Unsupported product image format: {filename}")
        image_path = (IMAGE_DIR / filename).resolve()
        if image_path.parent != IMAGE_DIR.resolve() or not image_path.is_file():
            raise ValueError(f"Product image was not found: {filename}")
        try:
            with Image.open(image_path) as check:
                check.verify()
        except Exception as error:
            raise ValueError(f"Product image is unreadable or corrupted: {filename}") from error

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




def _normalise_excel_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").strip().lower())


def _excel_serial_number(value: Any) -> str:
    if value is None:
        raise ValueError("Every product row must have an S.No value.")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    result = str(value).strip()
    if not result:
        raise ValueError("Every product row must have an S.No value.")
    return result


def _split_excel_features(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        values = value
    else:
        values = re.split(r"[,\n;|]", str(value))
    return [str(item).strip() for item in values if str(item).strip()]


def _read_batch_excel(content: bytes) -> list[dict[str, Any]]:
    try:
        from openpyxl import load_workbook
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as error:
        raise ValueError("Could not read the Excel file. Please upload a valid .xlsx or .xlsm workbook.") from error

    try:
        sheet = workbook.active
        rows = sheet.iter_rows(values_only=True)
        header_row = next(rows, None)
        if not header_row:
            raise ValueError("The Excel sheet is empty.")

        header_map = {_normalise_excel_header(value): index for index, value in enumerate(header_row) if value is not None}
        aliases = {
            "sno": ("sno", "serialno", "serialnumber", "productno", "productnumber", "id"),
            "product_name": ("productname", "name", "product"),
            "description": ("description", "productdescription", "details"),
            "features": ("features", "productfeatures", "keyfeatures"),
            "target_audience": ("targetaudience", "audience", "targetmarket"),
            "call_to_action": ("calltoaction", "cta", "action"),
        }
        columns: dict[str, int] = {}
        for field, names in aliases.items():
            for name in names:
                if name in header_map:
                    columns[field] = header_map[name]
                    break

        missing = [field for field in ("sno", "product_name", "description") if field not in columns]
        if missing:
            raise ValueError(
                "Excel is missing required columns: " + ", ".join(
                    {"sno": "S.No", "product_name": "Product Name", "description": "Description"}[field]
                    for field in missing
                ) + "."
            )

        products = []
        seen_snos = set()
        for row_number, values in enumerate(rows, start=2):
            if not values or all(value is None or str(value).strip() == "" for value in values):
                continue

            def cell(field: str):
                index = columns.get(field)
                return values[index] if index is not None and index < len(values) else None

            sno = _excel_serial_number(cell("sno"))
            if sno in seen_snos:
                raise ValueError(f"Duplicate S.No '{sno}' found in Excel row {row_number}.")
            seen_snos.add(sno)

            product_name = str(cell("product_name") or "").strip()
            description = str(cell("description") or "").strip()
            if not product_name or not description:
                raise ValueError(f"Excel row {row_number} must contain Product Name and Description.")

            products.append({
                "sno": sno,
                "product_name": product_name,
                "description": description,
                "features": _split_excel_features(cell("features")),
                "target_audience": str(cell("target_audience") or "").strip() or None,
                "call_to_action": str(cell("call_to_action") or "").strip() or "Learn more",
            })

        if not products:
            raise ValueError("The Excel sheet does not contain any product rows.")
        if len(products) > MAX_BATCH_PRODUCTS:
            raise ValueError(f"A batch can contain at most {MAX_BATCH_PRODUCTS} products.")
        return products
    finally:
        workbook.close()


def _extract_batch_zip(content: bytes, product_snos: set[str]) -> dict[str, list[str]]:
    if len(content) > MAX_ZIP_UPLOAD_SIZE:
        raise ValueError("The product image ZIP cannot exceed 250 MB.")

    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except Exception as error:
        raise ValueError("Could not read the ZIP file. Please upload a valid product-images ZIP.") from error

    image_map: dict[str, list[str]] = {sno: [] for sno in product_snos}
    total_uncompressed = 0
    image_count = 0

    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_IMAGE_COUNT + 500:
            raise ValueError("The ZIP contains too many files.")
        for info in infos:
            if info.is_dir():
                continue
            raw_name = info.filename.replace("\\", "/")
            path = PurePosixPath(raw_name)
            if path.is_absolute() or ".." in path.parts:
                raise ValueError("The ZIP contains an unsafe file path.")
            parts = [part for part in path.parts if part not in ("", ".")]
            if not parts or any(part.startswith("__MACOSX") for part in parts):
                continue
            filename = parts[-1]
            if filename == ".DS_Store":
                continue

            # Accept 1/image.jpg and optional wrapper directories such as
            # product_images/1/image.jpg or uploads/product_images/1/image.jpg.
            matching_folders = [
                index for index, part in enumerate(parts[:-1])
                if part in product_snos
            ]
            if len(matching_folders) != 1:
                folder = parts[0] if len(parts) > 1 else "(root)"
                raise ValueError(
                    f"ZIP path '{raw_name}' must be inside exactly one folder named with an Excel S.No."
                )
            folder_index = matching_folders[0]
            folder = parts[folder_index]
            if len(parts) - folder_index != 2:
                raise ValueError("Place product images directly inside each S.No folder.")

            suffix = Path(filename).suffix.lower()
            if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
                continue

            total_uncompressed += info.file_size
            image_count += 1
            if info.file_size > 10 * 1024 * 1024:
                raise ValueError(f"Image '{filename}' exceeds the 10 MB image limit.")
            if total_uncompressed > MAX_ZIP_UNCOMPRESSED_SIZE:
                raise ValueError("The uncompressed product images exceed 500 MB.")
            if image_count > MAX_ZIP_IMAGE_COUNT:
                raise ValueError("The ZIP contains too many product images.")

            try:
                saved = save_uploaded_image(archive.read(info))
            except ValueError as error:
                raise ValueError(f"Invalid image in product folder {folder}: {error}") from error
            image_map[folder].append(saved["filename"])

    missing = [sno for sno, filenames in image_map.items() if not filenames]
    if missing:
        raise ValueError(
            "No valid product images were found for S.No: " + ", ".join(sorted(missing, key=lambda value: (not value.isdigit(), value))) + "."
        )
    return image_map


async def _generate_one_batch_storyboard(batch_id: str, item: dict, semaphore: asyncio.Semaphore):
    product_id = item["id"]
    async with semaphore:
        update_batch_product(
            batch_id, product_id,
            status="generating_storyboard",
            stage="Generating storyboard",
            progress=5,
            error="",
        )
        try:
            product = ProductInput.model_validate(item["product"])
            images = item["image_files"]
            def update_storyboard_progress(percent: int, stage: str):
                update_batch_product(
                    batch_id, product_id,
                    status="generating_storyboard",
                    stage=stage,
                    progress=percent,
                    error="",
                )

            with track_token_usage() as usage:
                storyboard_model = await run_in_threadpool(
                    generate_scenes, product, images, update_storyboard_progress
                )
            storyboard = _storyboard_dict(storyboard_model)
            palette = await run_in_threadpool(resolve_palette, product.video_style, product.tone)
            update_batch_product(
                batch_id, product_id,
                status="storyboard_ready",
                stage="Storyboard ready for review",
                progress=100,
                storyboard=storyboard,
                palette=palette,
                token_usage=usage,
                error="",
            )
        except Exception as error:
            print(f"Batch storyboard generation failed for {item['product_name']}:", error)
            update_batch_product(
                batch_id, product_id,
                status="failed",
                stage="Storyboard generation failed",
                progress=0,
                error=str(error),
            )


async def _generate_batch_storyboards(batch_id: str):
    batch = get_batch(batch_id)
    if not batch:
        return
    semaphore = asyncio.Semaphore(5)
    tasks = [
        _generate_one_batch_storyboard(batch_id, item, semaphore)
        for item in batch["products"]
        if item["status"] in {"queued", "generating_storyboard"}
    ]
    await asyncio.gather(*tasks, return_exceptions=True)


async def _render_batch_product(
    batch_id: str,
    product_id: str,
    product: ProductInput,
    storyboard: dict,
    available_images: list[str],
    palette: dict[str, Any],
):
    generation_id = uuid.uuid4().hex
    batch = get_batch(batch_id)
    batch_name = batch["name"] if batch else "Product batch"
    item_state = get_batch_product(batch_id, product_id) or {}
    try:
        with track_token_usage(initial=item_state.get("token_usage", {})) as usage:
            render_task = asyncio.create_task(
                _render_and_save_video(
                    product,
                    storyboard,
                    available_images,
                    palette=palette,
                    generation_id=generation_id,
                    history_display_name=f"{product.product_name} · Batch: {batch_name}",
                    token_usage_ref=usage,
                )
            )
            while not render_task.done():
                progress = _get_generation_progress(generation_id)
                if progress:
                    update_batch_product(
                        batch_id, product_id,
                        status="rendering",
                        stage=progress.get("stage") or "Rendering video",
                        progress=progress.get("progress", 0),
                        error=progress.get("error") or "",
                    )
                await asyncio.sleep(0.6)
            result = await render_task
            final_usage = dict(usage)
        update_batch_product(
            batch_id, product_id,
            status="completed",
            stage="Video generated successfully",
            progress=100,
            storyboard=result["storyboard"],
            palette=palette,
            history_id=result["history_id"],
            video_filename=result["video"]["filename"],
            token_usage=final_usage,
            error="",
        )
    except Exception as error:
        print(f"Batch video rendering failed for product {product_id}:", error)
        update_batch_product(
            batch_id, product_id,
            status="failed",
            stage="Video rendering failed",
            progress=0,
            error=str(error),
        )


@app.on_event("startup")
async def resume_persisted_batches():
    """Resume unfinished batch work after a backend restart."""
    for batch in list_batches():
        storyboard_items = [item for item in batch["products"] if item["status"] in {"queued", "generating_storyboard"}]
        if storyboard_items:
            task = asyncio.create_task(_generate_batch_storyboards(batch["id"]))
            _batch_tasks.add(task)
            task.add_done_callback(_batch_tasks.discard)
        for item in batch["products"]:
            if item["status"] != "rendering":
                continue
            if not item.get("storyboard"):
                update_batch_product(batch["id"], item["id"], status="storyboard_ready", stage="Storyboard ready for review", progress=100)
                continue
            try:
                product_data = dict(item["product"])
                product_data["image_files"] = item["image_files"]
                product = ProductInput.model_validate(product_data)
                task = asyncio.create_task(_render_batch_product(
                    batch["id"], item["id"], product, item["storyboard"],
                    item["image_files"], item.get("palette") or resolve_palette(product.video_style, product.tone),
                ))
                _batch_tasks.add(task)
                task.add_done_callback(_batch_tasks.discard)
            except Exception as error:
                update_batch_product(batch["id"], item["id"], status="failed", stage="Could not resume rendering", progress=0, error=str(error))


@app.post("/batches/preview")
async def preview_batch_products(excel_file: UploadFile = File(...)):
    excel_content = await excel_file.read(20 * 1024 * 1024 + 1)
    await excel_file.close()
    if len(excel_content) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="The Excel file cannot exceed 20 MB.")
    if not (excel_file.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="Upload an Excel workbook in .xlsx or .xlsm format.")
    try:
        products = _read_batch_excel(excel_content)
        return {
            "status": "success",
            "products": [
                {"sno": product["sno"], "product_name": product["product_name"]}
                for product in products
            ],
        }
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.post("/batches")
async def create_batch_project(
    excel_file: UploadFile = File(...),
    images_zip: UploadFile = File(...),
    settings: str | None = Form(None),
    durations: str = Form("{}"),
):
    excel_content = await excel_file.read(20 * 1024 * 1024 + 1)
    zip_content = await images_zip.read(MAX_ZIP_UPLOAD_SIZE + 1)
    await excel_file.close()
    await images_zip.close()
    if len(excel_content) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="The Excel file cannot exceed 20 MB.")
    try:
        settings_data = {
            "video_style": "Modern",
            "header_font_family": "Arial",
            "header_text_size": 62,
            "content_font_family": "Arial",
            "content_text_size": 28,
            "aspect_ratio": "16:9",
            "video_resolution": "1080p",
            "tone": "Professional",
            "animation_color": "auto",
            "background_music": True,
            "background_music_filename": None,
            "voiceover": True,
        }
        if settings:
            legacy_settings = json.loads(settings)
            if not isinstance(legacy_settings, dict):
                raise ValueError("Video settings must be a JSON object.")
            settings_data.update(legacy_settings)

        durations_data = json.loads(durations)
        if not isinstance(durations_data, dict):
            raise ValueError("Product durations must be a JSON object keyed by Excel S.No.")

        excel_name = (excel_file.filename or "").lower()
        if not excel_name.endswith((".xlsx", ".xlsm")):
            raise ValueError("Upload an Excel workbook in .xlsx or .xlsm format.")
        if not (images_zip.filename or "").lower().endswith(".zip"):
            raise ValueError("Upload product images as a .zip file.")

        rows = _read_batch_excel(excel_content)
        image_map = _extract_batch_zip(zip_content, {row["sno"] for row in rows})
        products = []
        for row in rows:
            raw_duration = durations_data.get(row["sno"], 20)
            if isinstance(raw_duration, bool):
                raise ValueError(f"Video duration for '{row['product_name']}' must be a whole number between 5 and 240 seconds.")
            try:
                numeric_duration = float(raw_duration)
            except (TypeError, ValueError) as error:
                raise ValueError(f"Video duration for '{row['product_name']}' must be a whole number between 5 and 240 seconds.") from error
            if not numeric_duration.is_integer() or numeric_duration < 5 or numeric_duration > 240:
                raise ValueError(f"Video duration for '{row['product_name']}' must be a whole number between 5 and 240 seconds.")

            product_data = {
                **settings_data,
                "product_name": row["product_name"],
                "description": row["description"],
                "features": row["features"],
                "target_audience": row["target_audience"],
                "call_to_action": row["call_to_action"],
                "video_duration_seconds": int(numeric_duration),
                "image_urls": [],
                "image_files": image_map[row["sno"]],
            }
            product = ProductInput.model_validate(product_data)
            products.append({
                "sno": row["sno"],
                "product": product.model_dump(mode="json"),
                "image_files": image_map[row["sno"]],
            })

        batch = create_batch(
            name=Path(excel_file.filename or "Product batch").stem,
            settings=settings_data,
            products=products,
        )
        task = asyncio.create_task(_generate_batch_storyboards(batch["id"]))
        _batch_tasks.add(task)
        task.add_done_callback(_batch_tasks.discard)
        return {
            "status": "success",
            "message": "Batch created. Product storyboards are generating independently.",
            "batch": batch,
        }
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        print("Batch creation error:", error)
        raise HTTPException(status_code=500, detail="Could not create the batch project.")


@app.get("/batches")
def read_batch_projects():
    return {"status": "success", "batches": list_batches()}


@app.get("/batches/{batch_id}")
def read_batch_project(batch_id: str):
    batch = get_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch project not found.")
    return {"status": "success", "batch": batch}


@app.post("/batches/{batch_id}/products/{product_id}/render")
async def render_batch_product(
    batch_id: str,
    product_id: str,
    request: ApprovedVideoRequest,
):
    item = get_batch_product(batch_id, product_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Product was not found in this batch.")
    if item["status"] == "rendering":
        raise HTTPException(status_code=409, detail="This product is already rendering.")
    if not item["storyboard"]:
        raise HTTPException(status_code=409, detail="This product's storyboard is not ready yet.")

    try:
        product = request.product
        if product.product_name != item["product_name"]:
            raise ValueError("The submitted product does not match this batch item.")
        available_images = collect_product_images(product)
        normalize_scene_durations(request.storyboard, product.video_duration_seconds)
        validate_storyboard(
            storyboard=request.storyboard,
            requested_duration=product.video_duration_seconds,
            available_images=available_images,
            enforce_scene_pacing=True,
            expected_aspect_ratio=product.aspect_ratio,
        )
        storyboard = request.storyboard.model_dump(mode="json")
        update_batch_product(
            batch_id, product_id,
            status="rendering",
            stage="Preparing approved storyboard",
            progress=2,
            token_usage=item.get("token_usage", {}),
            storyboard=storyboard,
            palette=request.palette,
            error="",
        )
        task = asyncio.create_task(
            _render_batch_product(
                batch_id,
                product_id,
                product,
                storyboard,
                available_images,
                request.palette,
            )
        )
        _batch_tasks.add(task)
        task.add_done_callback(_batch_tasks.discard)
        return {
            "status": "accepted",
            "message": "This product is rendering independently.",
            "product_id": product_id,
        }
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/style-palette")
def get_style_palette(style: str = "Modern", tone: str = "Professional"):
    try:
        return {"status": "success", "palette": resolve_palette(style, tone)}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.post("/preview-motion-graphics")
def preview_motion_graphics(request: ScenePreviewRequest):
    """Return the transparent motion-graphics layer used by the scene editor."""
    try:
        scene = request.scene.model_dump(mode="json")
        filename = scene.get("image_filename")
        if filename:
            if Path(filename).name != filename:
                raise ValueError("Invalid image filename in scene preview.")
            image_path = (IMAGE_DIR / filename).resolve()
            if image_path.parent != IMAGE_DIR.resolve() or not image_path.is_file():
                raise ValueError("Scene preview image was not found.")
            from PIL import Image
            with Image.open(image_path) as check:
                check.verify()

        video_size = get_video_dimensions(request.aspect_ratio, request.video_resolution)
        overlay = create_scene_motion_overlay(
            scene=scene,
            video_size=video_size,
            video_style=request.video_style,
            palette=request.palette,
            header_font_family=request.header_font_family,
            header_text_size=request.header_text_size,
            content_font_family=request.content_font_family,
            content_text_size=request.content_text_size,
        )
        buffer = io.BytesIO()
        overlay.save(buffer, format="PNG", optimize=True)
        return Response(
            content=buffer.getvalue(),
            media_type="image/png",
            headers={"Cache-Control": "no-store"},
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        print("Motion-graphics preview error:", error)
        raise HTTPException(status_code=500, detail="Could not render the motion-graphics preview.")


@app.post("/preview-scene")
def preview_scene(request: ScenePreviewRequest):
    """Return a still frame rendered by the exact scene renderer used for export."""
    clip = None
    try:
        scene = request.scene.model_dump(mode="json")
        filename = scene.get("image_filename")
        if filename:
            if Path(filename).name != filename:
                raise ValueError("Invalid image filename in scene preview.")
            image_path = (IMAGE_DIR / filename).resolve()
            if image_path.parent != IMAGE_DIR.resolve() or not image_path.is_file():
                raise ValueError("Scene preview image was not found.")
            # Verify the source image before handing it to the renderer.
            from PIL import Image
            with Image.open(image_path) as check:
                check.verify()

        video_size = get_video_dimensions(request.aspect_ratio, request.video_resolution)
        clip, _ = create_scene_clip(
            scene=scene,
            video_size=video_size,
            video_style=request.video_style,
            palette=request.palette,
            header_font_family=request.header_font_family,
            header_text_size=request.header_text_size,
            content_font_family=request.content_font_family,
            content_text_size=request.content_text_size,
        )
        # Mid-scene exposes the actual AI-authored motion-graphics composition,
        # while using the same frame function and geometry as the final MP4.
        preview_time = min(float(scene["duration_seconds"]) * 0.55,
                           max(0.0, float(scene["duration_seconds"]) - 1 / 24))
        frame = clip.get_frame(preview_time)
        from PIL import Image
        image = Image.fromarray(frame.astype("uint8"), mode="RGB")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", optimize=True)
        return Response(content=buffer.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        print("Scene preview error:", error)
        raise HTTPException(status_code=500, detail="Could not render this scene preview.")
    finally:
        if clip is not None:
            clip.close()


def _research_and_enrich_product(product: ProductInput) -> ProductInput:
    """Research, validate product claims, and discover images before storyboard creation."""
    if not product.product_url:
        # Manual product details remain valid user-provided input. Do not pretend
        # they were externally verified.
        if not product.description.strip() and not product.features:
            raise ValueError("No product details were supplied. Add a description/features or provide a product URL.")
        data = product.model_dump()
        data["content_validation"] = {
            "method": "user-provided information",
            "accepted_claim_count": 0,
            "manual_content_present": True,
            "limitation": "User-provided details were not independently verified against public sources.",
        }
        return ProductInput.model_validate(data)

    result = research_product(product.product_name, product.product_url)
    validated = validate_product_research(
        product.product_name,
        result,
        manual_description=product.description,
        manual_features=product.features,
    )
    description = validated["description"]
    features = validated["features"]

    if not description and not features:
        raise ValueError(
            "We could not verify usable details for this exact product from the supplied URL or public sources. "
            "Please add a short description or product features and try again."
        )

    data = product.model_dump()
    data["description"] = description
    data["features"] = features
    data["research_sources"] = validated["validated_sources"] or result.get("sources") or []
    data["research_warnings"] = list(result.get("warnings") or [])
    data["research_warnings"].extend(
        [f"Conflicting claims excluded: {claim}" for claim in validated["conflicting_claims"][:5]]
    )
    data["validated_claims"] = validated["validated_claims"]
    data["content_validation"] = validated["validation_summary"]
    data["product_url"] = product.product_url
    data["scraped_image_urls"] = list(dict.fromkeys(result.get("image_urls") or []))[:12]
    data["image_research_sources"] = result.get("image_search_results") or []
    return ProductInput.model_validate(data)


@app.post("/generate-storyboard")
def create_storyboard(
    product: ProductInput,
    generation_id: str | None = Header(default=None, alias="X-Generation-ID"),
):
    try:
        generation_id = _validate_generation_id(generation_id)
        with track_token_usage() as usage:
            _set_generation_progress(generation_id, 12, "Reading product information")
            product = _research_and_enrich_product(product)
            _set_generation_progress(generation_id, 25, "Checking product images")
            images = collect_product_images(product)
            # Persist resolved local image filenames so the review editor can
            # preview/select both uploaded and automatically discovered images.
            product = product.model_copy(update={
                "image_files": images,
                "image_urls": [],
                "scraped_image_urls": [],
            })
            _set_generation_progress(generation_id, 30, "Generating storyboard")

            def update_storyboard_progress(percent: int, stage: str):
                overall = 30 + round(percent * 0.70)
                _set_generation_progress(generation_id, overall, stage)

            storyboard = generate_scenes(product, images, update_storyboard_progress)
            token_usage = calculate_usage_cost(usage)
        _set_generation_progress(
            generation_id, 100, "Storyboard ready for review", status="completed"
        )
        return {
            "status": "success",
            "message": "Storyboard generated successfully!",
            "storyboard": _storyboard_dict(storyboard),
            "product": product.model_dump(mode="json"),
            "token_usage": token_usage,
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
    history_display_name: str | None = None,
    token_usage_base: dict | None = None,
    token_usage_ref: dict | None = None,
):
    unique_id = uuid.uuid4().hex
    selected_duration = float(product.video_duration_seconds)

    # Final timing safety net for every generation path (new, approved, or edited).
    # Repair scene timings automatically before any strict consistency checks.
    storyboard_model = Storyboard.model_validate(storyboard)
    normalize_scene_durations(storyboard_model, selected_duration)
    storyboard = storyboard_model.model_dump(mode="json")

    storyboard_duration = float(storyboard["total_duration_seconds"])
    scene_duration = sum(float(scene["duration_seconds"]) for scene in storyboard["scenes"])
    if abs(storyboard_duration - selected_duration) > .001 or abs(scene_duration - selected_duration) > .001:
        raise ValueError(
            "Automatic scene-duration balancing could not match the requested video duration."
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
    current_usage = token_usage_ref if token_usage_ref is not None else (token_usage_base or {})
    history_entry = save_history_entry(
        product_data=history_input,
        video_filename=video_filename,
        storyboard=storyboard,
        display_name=history_display_name,
        token_usage=current_usage,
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
        "token_usage": history_entry.get("token_usage", current_usage),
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

        # Track all Gemini usage across storyboard, animation and voiceover support.
        with track_token_usage() as usage:
            available_images = collect_product_images(product)
            print("Generating and validating storyboard...")
            storyboard = _storyboard_dict(generate_scenes(product, available_images))
            return await _render_and_save_video(
                product,
                storyboard,
                available_images,
                generation_id=generation_id,
                token_usage_ref=usage,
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
        # User-approved scene timings can differ slightly from the selected total.
        # Rebalance them before validation so the user never has to fix the sum manually.
        normalize_scene_durations(request.storyboard, product.video_duration_seconds)
        validate_storyboard(
            storyboard=request.storyboard,
            requested_duration=product.video_duration_seconds,
            available_images=available_images,
            enforce_scene_pacing=True,
            expected_aspect_ratio=product.aspect_ratio,
        )
        storyboard = request.storyboard.model_dump(mode="json")
        with track_token_usage(initial=request.token_usage) as usage:
            result = await _render_and_save_video(
                product, storyboard, available_images, palette=request.palette,
                generation_id=generation_id, token_usage_ref=usage,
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
        # Apply the same automatic timing correction to history edits.
        normalize_scene_durations(request.storyboard, product.video_duration_seconds)
        validate_storyboard(
            storyboard=request.storyboard,
            requested_duration=product.video_duration_seconds,
            available_images=available_images,
            enforce_scene_pacing=True,
            expected_aspect_ratio=product.aspect_ratio,
        )
        with track_token_usage() as usage:
            result = await _render_and_save_video(
                product, request.storyboard.model_dump(mode="json"), available_images,
                palette=request.palette, generation_id=generation_id,
                token_usage_ref=usage,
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
        ("Body_create_batch_project_batches_post", "excel_file"),
        ("Body_create_batch_project_batches_post", "images_zip"),
    ):
        form_schema = schemas.get(upload_name)
        properties = form_schema.get("properties", {}) if isinstance(form_schema, dict) else {}
        file_schema = properties.get(field_name) if isinstance(properties, dict) else None
        if isinstance(file_schema, dict):
            if field_name == "files":
                file_schema = file_schema.get("items")
            if isinstance(file_schema, dict):
                file_schema.pop("contentMediaType", None)
                file_schema["format"] = "binary"
    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = custom_openapi
