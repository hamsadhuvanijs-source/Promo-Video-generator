
from pathlib import Path
from io import BytesIO
from uuid import uuid4
from urllib.parse import urlparse, urljoin
import ipaddress
import socket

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


def _validate_public_image_url(image_url: str) -> str:
    parsed = urlparse(str(image_url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only public HTTP and HTTPS image URLs are allowed")
    if parsed.username or parsed.password:
        raise ValueError("Image URLs containing credentials are not allowed")
    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("Local image URLs are not allowed")
    try:
        addresses = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addresses = {
                ipaddress.ip_address(item[4][0])
                for item in socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
            }
        except OSError as error:
            raise ValueError("Image host could not be resolved") from error
    if not addresses or any(
        address.is_private or address.is_loopback or address.is_link_local
        or address.is_multicast or address.is_reserved or address.is_unspecified
        for address in addresses
    ):
        raise ValueError("Private or local image URLs are not allowed")
    return str(image_url).strip()


# 2. Download images from public URLs, validating every redirect target.
def download_image(image_url: str):
    current = _validate_public_image_url(image_url)
    headers = {"User-Agent": "Mozilla/5.0 (compatible; ProductVideoImageFetcher/1.0)"}
    try:
        for _ in range(5):
            current = _validate_public_image_url(current)
            with requests.get(current, headers=headers, timeout=(5, 15), stream=True, allow_redirects=False) as response:
                if response.is_redirect or response.is_permanent_redirect:
                    location = response.headers.get("Location")
                    if not location:
                        raise ValueError("Image server returned an invalid redirect")
                    current = urljoin(current, location)
                    continue
                response.raise_for_status()
                content_type = (response.headers.get("Content-Type") or "").lower()
                if content_type and not content_type.startswith("image/") and "octet-stream" not in content_type:
                    raise ValueError("The URL did not return an image")
                content = response.raw.read(MAX_IMAGE_SIZE + 1, decode_content=True)
                if len(content) > MAX_IMAGE_SIZE:
                    raise ValueError("Image size cannot exceed 10 MB")
                return validate_and_save_image(content)
        raise ValueError("Image URL redirected too many times")
    except requests.RequestException as error:
        raise ValueError("Could not download image from the URL") from error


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
