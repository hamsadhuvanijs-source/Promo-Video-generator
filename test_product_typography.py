import unittest
from pydantic import ValidationError

from models.product import FontFamily, ProductInput
from services.video_renderer import FONT_FAMILY_PATHS, get_font


class ProductTypographyTests(unittest.TestCase):
    PRODUCT_DATA = {
        "product_name": "Sample product",
        "description": "A product description.",
        "features": ["A feature"],
        "call_to_action": "Learn more",
    }

    def test_video_duration_accepts_four_minutes_and_rejects_longer(self):
        product = ProductInput(**self.PRODUCT_DATA, video_duration_seconds=240)
        self.assertEqual(product.video_duration_seconds, 240)
        minimum_duration = ProductInput(**self.PRODUCT_DATA, video_duration_seconds=5)
        self.assertEqual(minimum_duration.video_duration_seconds, 5)

        with self.assertRaises(ValidationError):
            ProductInput(**self.PRODUCT_DATA, video_duration_seconds=241)

    def test_header_and_content_typography_are_independent(self):
        product = ProductInput(
            **self.PRODUCT_DATA,
            header_font_family="Impact",
            header_text_size=96,
            content_font_family="Consolas",
            content_text_size=16,
        )

        self.assertEqual(product.header_font_family, "Impact")
        self.assertEqual(product.header_text_size, 96)
        self.assertEqual(product.content_font_family, "Consolas")
        self.assertEqual(product.content_text_size, 16)

    def test_legacy_typography_settings_map_to_header_and_content(self):
        product = ProductInput(
            **self.PRODUCT_DATA,
            font_family="Cambria",
            text_size=62,
        )

        self.assertEqual(product.header_font_family, "Cambria")
        self.assertEqual(product.content_font_family, "Cambria")
        self.assertEqual(product.header_text_size, 62)
        self.assertEqual(product.content_text_size, 28)

    def test_all_supported_font_families_load(self):
        self.assertEqual(set(FONT_FAMILY_PATHS), set(FontFamily.__args__))
        for font_family in FONT_FAMILY_PATHS:
            with self.subTest(font_family=font_family):
                ProductInput(**self.PRODUCT_DATA, header_font_family=font_family)
                self.assertIsNotNone(get_font(24, font_family=font_family))


if __name__ == "__main__":
    unittest.main()
