import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

import main
from models.product import ProductInput
from models.storyboard import Storyboard


class HistoryVideoEditTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.product_data = {
            "product_name": "Sample product",
            "description": "A useful product.",
            "features": ["A feature"],
            "call_to_action": "Learn more",
            "video_duration_seconds": 10,
            "image_files": ["frame.jpg"],
            "image_urls": ["https://example.com/frame.jpg"],
        }
        self.storyboard = Storyboard(
            product_name="Sample product",
            total_duration_seconds=10,
            scenes=[
                {
                    "duration_seconds": 10,
                    "image_filename": "frame.jpg",
                    "layout": "full_screen_overlay",
                    "title": "Sample product",
                    "caption": "A useful product.",
                    "points": ["A feature"],
                    "text_position": "center",
                    "animation": "fade",
                    "narration": "Learn more about this useful product.",
                }
            ],
        )

    async def test_edit_reuses_saved_images_and_creates_a_revised_video(self):
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            (output_dir / "original.mp4").write_bytes(b"original")
            entry = {
                "id": "original-id",
                "video_filename": "original.mp4",
                "input_data": ProductInput.model_validate(self.product_data).model_dump(mode="json"),
                "storyboard": self.storyboard.model_dump(),
            }
            rendered_result = {"history_id": "revised-id", "status": "success"}
            palette = {
                "background": "#111927",
                "accent": "#4B91DC",
                "text": "#FAFCFF",
                "muted": "#DAE2EB",
                "background_type": "linear",
                "background_colors": ["#111927", "#4B91DC", "#FAFCFF"],
                "background_angle": 45,
            }
            with (
                patch("main.OUTPUT_DIR", output_dir),
                patch("main.get_history_entry", return_value=entry),
                patch("main._validate_generation_id", return_value="request-id"),
                patch("main._set_generation_progress"),
                patch("main.collect_product_images", return_value=["frame.jpg"]),
                patch("main.validate_storyboard"),
                patch("main._render_and_save_video", new_callable=AsyncMock, return_value=rendered_result) as render,
            ):
                result = await main.create_edited_history_video(
                    "original-id",
                    main.EditHistoryVideoRequest(
                        product=ProductInput.model_validate({
                            **self.product_data,
                            "header_font_family": "Georgia",
                            "content_font_family": "Consolas",
                            "header_text_size": 74,
                            "content_text_size": 32,
                        }),
                        storyboard=self.storyboard,
                        palette=palette,
                    ),
                    "request-id",
                )

        product = render.await_args.args[0]
        self.assertEqual(product.image_urls, [])
        self.assertEqual(product.image_files, ["frame.jpg"])
        self.assertEqual(product.header_font_family, "Georgia")
        self.assertEqual(product.content_font_family, "Consolas")
        self.assertEqual(product.header_text_size, 74)
        self.assertEqual(product.content_text_size, 32)
        self.assertEqual(render.await_args.kwargs["palette"], palette)
        self.assertEqual(result["history_id"], "revised-id")
        self.assertIn("original video is still in History", result["message"])

    async def test_legacy_history_entry_cannot_be_edited(self):
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            (output_dir / "original.mp4").write_bytes(b"original")
            entry = {
                "id": "legacy-id",
                "video_filename": "original.mp4",
                "input_data": {"legacy": True},
                "storyboard": None,
            }
            with (
                patch("main.OUTPUT_DIR", output_dir),
                patch("main.get_history_entry", return_value=entry),
                patch("main._validate_generation_id", return_value="request-id"),
                patch("main._set_generation_progress"),
            ):
                with self.assertRaises(HTTPException) as raised:
                    await main.create_edited_history_video(
                        "legacy-id",
                        main.EditHistoryVideoRequest(
                            product=ProductInput.model_validate(self.product_data),
                            storyboard=self.storyboard,
                            palette={
                                "background": "#111927",
                                "accent": "#4B91DC",
                                "text": "#FAFCFF",
                                "muted": "#DAE2EB",
                            },
                        ),
                        "request-id",
                    )

        self.assertEqual(raised.exception.status_code, 400)

    def test_uploaded_image_route_serves_only_local_image_files(self):
        with tempfile.TemporaryDirectory() as directory:
            image_dir = Path(directory)
            image_file = image_dir / "frame.jpg"
            image_file.write_bytes(b"image")

            with patch("main.IMAGE_DIR", image_dir):
                response = main.get_uploaded_image("frame.jpg")
                self.assertEqual(Path(response.path), image_file)
                with self.assertRaises(HTTPException) as raised:
                    main.get_uploaded_image("..\\outside.jpg")

        self.assertEqual(raised.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
