import unittest

from services.product_research import _extract_product_data, _product_identity_match
from services.product_validation import validate_product_research
from services.asset_manager import _validate_public_image_url


class ProductResearchValidationTests(unittest.TestCase):
    def test_extracts_metadata_jsonld_and_gallery_images(self):
        page = '''<html><head>
        <title>Acme Sonic X2 Headphones</title>
        <meta property="og:image" content="/images/sonic-x2.jpg">
        <meta property="og:description" content="Acme Sonic X2 wireless headphones with active noise cancellation.">
        </head><body><img src="/images/gallery.webp" alt="Acme Sonic X2">
        <script type="application/ld+json">{"@type":"Product","name":"Acme Sonic X2 Headphones","image":["/images/main.jpg"]}</script>
        </body></html>'''
        result = _extract_product_data(page, "https://shop.example/item", "test")
        self.assertEqual(result["product_name"], "Acme Sonic X2 Headphones")
        self.assertIn("https://shop.example/images/main.jpg", result["image_urls"])
        self.assertIn("https://shop.example/images/sonic-x2.jpg", result["image_urls"])

    def test_rejects_wrong_model(self):
        self.assertTrue(_product_identity_match("Acme Sonic X2 Headphones", "Acme Sonic X2"))
        self.assertFalse(_product_identity_match("Acme Sonic X3 Headphones", "Acme Sonic X2"))

    def test_only_matching_source_claims_are_used(self):
        research = {"evidence": [
            {"product_name": "Acme Sonic X2 Headphones", "description": "Acme Sonic X2 headphones provide 40 hour battery life.", "features": ["Active noise cancellation"], "source": {"name": "Product page", "url": "https://example.com/x2"}},
            {"product_name": "Acme Sonic X3 Headphones", "description": "Acme Sonic X3 has 60 hour battery life.", "features": [], "source": {"name": "Wrong model", "url": "https://example.com/x3"}},
        ]}
        result = validate_product_research("Acme Sonic X2", research)
        self.assertIn("40 hour battery life", result["description"])
        self.assertNotIn("60 hour battery life", result["description"])
        self.assertEqual(result["validation_summary"]["rejected_source_count"], 1)

    def test_rejects_private_image_urls(self):
        with self.assertRaises(ValueError):
            _validate_public_image_url("http://127.0.0.1/private.png")
        with self.assertRaises(ValueError):
            _validate_public_image_url("http://192.168.1.5/image.png")


if __name__ == "__main__":
    unittest.main()
