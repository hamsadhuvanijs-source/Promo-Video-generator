
from pathlib import Path
from io import BytesIO
from uuid import uuid4
from urllib.parse import urlparse

import requests

from PIL import Image, ImageOps, UnidentifiedImageError


# Project directories
BASE_DIR = Path(__file__).resolve().parent.parent

IMAGE_DIR = BASE_DIR / "assets" / "images"
PROCESSED_DIR = BASE_DIR / "assets" / "processed"

IMAGE_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)


# Maximum image size: 10 MB
MAX_IMAGE_SIZE = 10 * 1024 * 1024


# Video dimensions
VIDEO_DIMENSIONS = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080)
}


# Validate and save an image
def validate_and_save_image(content: bytes):

    if len(content) > MAX_IMAGE_SIZE:
        raise ValueError("Image size cannot exceed 10 MB")

    try:
        image = Image.open(BytesIO(content))
        image.verify()

        image = Image.open(BytesIO(content))

        if image.format not in ["JPEG", "PNG", "WEBP"]:
            raise ValueError(
                "Only JPEG, PNG and WEBP images are allowed"
            )

        extension = {
            "JPEG": ".jpg",
            "PNG": ".png",
            "WEBP": ".webp"
        }[image.format]

        filename = f"{uuid4().hex}{extension}"
        file_path = IMAGE_DIR / filename

        file_path.write_bytes(content)

        return {
            "filename": filename,
            "path": f"assets/images/{filename}"
        }

    except (UnidentifiedImageError, OSError):
        raise ValueError("Invalid image file")


# 1. Save uploaded images
def save_uploaded_image(file_content: bytes):

    return validate_and_save_image(file_content)


# 2. Download images from URLs
def download_image(image_url: str):

    parsed_url = urlparse(image_url)

    if parsed_url.scheme not in ["http", "https"]:
        raise ValueError("Only HTTP and HTTPS image URLs are allowed")

    try:
        with requests.get(
            image_url,
            timeout=15,
            stream=True
        ) as response:

            response.raise_for_status()

            content = response.raw.read(MAX_IMAGE_SIZE + 1)

        if len(content) > MAX_IMAGE_SIZE:
            raise ValueError("Image size cannot exceed 10 MB")

        return validate_and_save_image(content)

    except requests.RequestException:
        raise ValueError("Could not download image from the URL")


# 3. Prepare images for video
def process_image(
    filename: str,
    aspect_ratio: str = "16:9",
    fit_mode: str = "contain"
):

    if aspect_ratio not in VIDEO_DIMENSIONS:
        raise ValueError("Unsupported aspect ratio")

    if fit_mode not in ["contain", "cover"]:
        raise ValueError("Fit mode must be contain or cover")

    # Prevent directory traversal
    if Path(filename).name != filename:
        raise ValueError("Invalid filename")

    source_path = IMAGE_DIR / filename

    if not source_path.is_file():
        raise ValueError("Image not found")

    try:
        with Image.open(source_path) as original:

            image = ImageOps.exif_transpose(original)

            # Convert image to RGB
            if image.mode not in ["RGB", "RGBA"]:
                image = image.convert("RGBA")

            if image.mode == "RGBA":
                background = Image.new(
                    "RGB",
                    image.size,
                    (245, 245, 245)
                )

                background.paste(
                    image,
                    mask=image.getchannel("A")
                )

                image = background

            else:
                image = image.convert("RGB")

            target_size = VIDEO_DIMENSIONS[aspect_ratio]

            if fit_mode == "contain":

                resized = ImageOps.contain(
                    image,
                    target_size,
                    method=Image.Resampling.LANCZOS
                )

                canvas = Image.new(
                    "RGB",
                    target_size,
                    (245, 245, 245)
                )

                x = (target_size[0] - resized.width) // 2
                y = (target_size[1] - resized.height) // 2

                canvas.paste(resized, (x, y))

            else:

                canvas = ImageOps.fit(
                    image,
                    target_size,
                    method=Image.Resampling.LANCZOS,
                    centering=(0.5, 0.5)
                )

            output_filename = f"processed_{uuid4().hex}.jpg"
            output_path = PROCESSED_DIR / output_filename

            canvas.save(
                output_path,
                format="JPEG",
                quality=95
            )

            return {
                "filename": output_filename,
                "path": f"assets/processed/{output_filename}",
                "width": target_size[0],
                "height": target_size[1],
                "aspect_ratio": aspect_ratio,
                "fit_mode": fit_mode
            }

    except (UnidentifiedImageError, OSError):
        raise ValueError("Could not process this image")
