import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from models.product import ProductInput
from models.storyboard import (
    SUPPORTED_LAYOUTS_BY_ASPECT_RATIO,
    Scene,
    Storyboard,
)
from services.scene_generator import (
    _balance_image_layouts,
    _normalize_scene_durations,
    _reserve_cta_time,
    build_storyboard_prompt,
    generate_scenes,
)
from services.storyboard_validator import scene_count_bounds, validate_storyboard
from services.video_renderer import (
    _image_panel_geometry,
    create_scene_clip,
    create_scene_image,
    load_product_image,
    resolve_style,
)


def make_scene(duration=6.5, image="product.png", layout="split_right"):
    return Scene(
        duration_seconds=duration,
        image_filename=image,
        layout=layout,
        title="Product feature",
        caption="A useful product detail.",
        points=["Designed for everyday use."],
        text_position="center",
        animation="fade",
        image_animation="none",
        text_animation="fade",
        transition="crossfade",
        narration="A useful product detail.",
    )


def make_storyboard(scene_count, duration, layout="split_right"):
    return Storyboard(
        product_name="Test product",
        total_duration_seconds=duration,
        scenes=[make_scene(duration / scene_count, layout=layout) for _ in range(scene_count)],
    )


class ScenePacingTests(unittest.TestCase):
    def test_long_duration_targets_six_to_seven_second_scenes(self):
        minimum, maximum, target = scene_count_bounds(130)
        self.assertEqual((minimum, maximum, target), (17, 26, 20))

        storyboard = make_storyboard(target, 130)
        _normalize_scene_durations(storyboard, 130)
        self.assertEqual(sum(scene.duration_seconds for scene in storyboard.scenes), 130)
        self.assertTrue(all(5 <= scene.duration_seconds <= 8 for scene in storyboard.scenes))

    def test_short_duration_allows_scenes_below_five_seconds(self):
        self.assertEqual(scene_count_bounds(9), (2, 2, 2))
        storyboard = make_storyboard(2, 9)
        _normalize_scene_durations(storyboard, 9)

        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "product.png"
            Image.new("RGB", (8, 8), (255, 0, 0)).save(image_path)
            with patch("services.storyboard_validator.IMAGE_DIR", Path(temp_dir)):
                validate_storyboard(storyboard, 9, ["product.png"], enforce_scene_pacing=True)

        self.assertEqual([scene.duration_seconds for scene in storyboard.scenes], [4.5, 4.5])

    def test_pacing_validation_rejects_scenes_over_eight_seconds(self):
        storyboard = make_storyboard(2, 12)
        storyboard.scenes[0].duration_seconds = 8.5
        storyboard.scenes[1].duration_seconds = 3.5

        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "product.png"
            Image.new("RGB", (8, 8), (255, 0, 0)).save(image_path)
            with patch("services.storyboard_validator.IMAGE_DIR", Path(temp_dir)):
                with self.assertRaisesRegex(ValueError, "8-second maximum"):
                    validate_storyboard(storyboard, 12, ["product.png"], enforce_scene_pacing=True)

    def test_cta_time_reservation_preserves_scene_pacing(self):
        storyboard = make_storyboard(20, 130)
        _reserve_cta_time(
            storyboard,
            130,
            "One two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen",
        )

        durations = [scene.duration_seconds for scene in storyboard.scenes]
        self.assertAlmostEqual(sum(durations), 130)
        self.assertEqual(durations[-1], 8)
        self.assertTrue(all(5 <= duration <= 8 for duration in durations))

    def test_underproduced_storyboard_is_retried_and_paced(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "product.png"
            Image.new("RGB", (8, 8), (255, 0, 0)).save(image_path)
            product = ProductInput(
                product_name="Test product",
                description="A product for testing.",
                features=["Feature one", "Feature two"],
                video_duration_seconds=130,
                call_to_action="Shop now",
                image_files=["product.png"],
                voiceover=False,
            )
            underproduced = make_storyboard(12, 130).model_dump()
            corrected = make_storyboard(20, 130).model_dump()
            corrected["scenes"][1].update({
                "text_position": "bottom",
                "animation": "bounce",
                "image_animation": "slide_left",
                "text_animation": "zoom_in",
                "transition": "fade",
                "layout": "not-a-layout",
            })
            with (
                patch("services.storyboard_validator.IMAGE_DIR", Path(temp_dir)),
                patch(
                    "services.scene_generator.generate_content",
                    side_effect=[json.dumps(underproduced), json.dumps(corrected)],
                ) as generate,
            ):
                storyboard = generate_scenes(product, ["product.png"])

        self.assertEqual(generate.call_count, 2)
        self.assertEqual(len(storyboard["scenes"]), 20)
        self.assertTrue(all(5 <= scene["duration_seconds"] <= 8 for scene in storyboard["scenes"]))
        self.assertEqual(sum(scene["duration_seconds"] for scene in storyboard["scenes"]), 130)
        repaired_scene = storyboard["scenes"][1]
        self.assertEqual(repaired_scene["text_position"], "bottom_left")
        self.assertEqual(repaired_scene["animation"], "fade")
        self.assertEqual(repaired_scene["image_animation"], "pan_left")
        self.assertEqual(repaired_scene["text_animation"], "fade")
        self.assertIn(
            repaired_scene["transition"],
            {"crossfade", "slide_left", "slide_right", "slide_up", "slide_down", "wipe_left", "wipe_right", "zoom"},
        )
        self.assertIn(repaired_scene["layout"], SUPPORTED_LAYOUTS_BY_ASPECT_RATIO["16:9"])

    def test_prompts_offer_only_layouts_for_the_selected_aspect_ratio(self):
        product = ProductInput(
            product_name="Test product",
            description="A product for testing.",
            features=["Feature one"],
            call_to_action="Shop now",
            voiceover=False,
        )
        for aspect_ratio, layouts in SUPPORTED_LAYOUTS_BY_ASPECT_RATIO.items():
            product.aspect_ratio = aspect_ratio
            prompt = build_storyboard_prompt(product, ["product.png"])
            self.assertIn(f"VIDEO ASPECT RATIO:\n{aspect_ratio}", prompt)
            for layout in layouts:
                self.assertIn(f"- {layout}:", prompt)
            incompatible = set(
                layout
                for ratio, ratio_layouts in SUPPORTED_LAYOUTS_BY_ASPECT_RATIO.items()
                if ratio != aspect_ratio
                for layout in ratio_layouts
            ) - set(layouts)
            for layout in incompatible:
                self.assertNotIn(f"- {layout}:", prompt)

    def test_aspect_ratio_validation_rejects_incompatible_templates(self):
        storyboard = make_storyboard(2, 12, layout="square_stack")

        with tempfile.TemporaryDirectory() as temp_dir:
            Image.new("RGB", (8, 8), (255, 0, 0)).save(Path(temp_dir) / "product.png")
            with patch("services.storyboard_validator.IMAGE_DIR", Path(temp_dir)):
                with self.assertRaisesRegex(ValueError, "not supported for 16:9"):
                    validate_storyboard(
                        storyboard,
                        12,
                        ["product.png"],
                        expected_aspect_ratio="16:9",
                    )


class SceneLayoutTests(unittest.TestCase):
    def test_single_scene_is_converted_to_compatible_aspect_layout(self):
        storyboard = make_storyboard(1, 6.5, layout="split_right")
        _balance_image_layouts(storyboard, "1:1")

        self.assertIn(
            storyboard.scenes[0].layout,
            SUPPORTED_LAYOUTS_BY_ASPECT_RATIO["1:1"],
        )

    def test_each_aspect_ratio_has_valid_image_and_text_regions(self):
        dimensions = {"1:1": (1080, 1080), "16:9": (1920, 1080), "9:16": (1080, 1920)}
        for aspect_ratio, layouts in SUPPORTED_LAYOUTS_BY_ASPECT_RATIO.items():
            width, height = dimensions[aspect_ratio]
            for layout in layouts:
                if layout == "full_screen_overlay":
                    continue
                image_size, (image_x, image_y), (text_x, text_y, text_w, text_h) = (
                    _image_panel_geometry(layout, (width, height))
                )
                self.assertGreater(image_size[0], 0)
                self.assertGreater(image_size[1], 0)
                self.assertGreater(text_w, 0)
                self.assertGreater(text_h, 0)
                self.assertLessEqual(image_x + image_size[0], width)
                self.assertLessEqual(image_y + image_size[1], height)
                self.assertLessEqual(text_x + text_w, width)
                self.assertLessEqual(text_y + text_h, height)

    def test_layout_balancing_varies_repeated_image_scenes(self):
        storyboard = make_storyboard(10, 65)
        _balance_image_layouts(storyboard, "16:9")
        layouts = [scene.layout for scene in storyboard.scenes]
        self.assertGreaterEqual(len(set(layouts)), 3)
        self.assertTrue(all(left != right for left, right in zip(layouts, layouts[1:])))
        self.assertLessEqual(max(layouts.count(layout) for layout in set(layouts)), 4)
        self.assertTrue(set(layouts).issubset(SUPPORTED_LAYOUTS_BY_ASPECT_RATIO["16:9"]))

    def test_image_contain_preserves_original_edges(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            Image.new("RGB", (20, 10), (220, 20, 20)).save(Path(temp_dir) / "product.png")
            with patch("services.video_renderer.IMAGE_DIR", Path(temp_dir)):
                panel = load_product_image(
                    "product.png",
                    (100, 100),
                    fit="contain",
                    background=(17, 25, 39),
                )

        self.assertEqual(panel.getpixel((50, 50)), (220, 20, 20))
        self.assertEqual(panel.getpixel((50, 5)), (17, 25, 39))

    def test_vertical_layouts_render_image_and_text_in_correct_regions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "product.png"
            Image.new("RGB", (20, 20), (220, 20, 20)).save(image_path)
            theme = resolve_style("modern")
            with patch("services.video_renderer.IMAGE_DIR", Path(temp_dir)):
                top_scene = make_scene(image="product.png", layout="image_top").model_dump()
                bottom_scene = make_scene(image="product.png", layout="image_bottom").model_dump()
                top_image = create_scene_image(top_scene, (160, 200))
                bottom_image = create_scene_image(bottom_scene, (160, 200))
                top_clip, top_final_frame = create_scene_clip(top_scene, (160, 200), "modern")
                bottom_clip, bottom_final_frame = create_scene_clip(bottom_scene, (160, 200), "modern")
                top_frame = top_clip.get_frame(0.5)
                bottom_frame = bottom_clip.get_frame(0.5)
                top_clip.close()
                bottom_clip.close()

        self.assertEqual(top_image.getpixel((80, 55)), (220, 20, 20))
        self.assertEqual(top_image.getpixel((0, 0)), theme["panel"])
        self.assertEqual(top_image.getpixel((0, 199)), theme["panel"])
        self.assertEqual(bottom_image.getpixel((0, 0)), theme["panel"])
        self.assertEqual(bottom_image.getpixel((80, 145)), (220, 20, 20))
        self.assertEqual(tuple(top_final_frame.getpixel((80, 55))), (220, 20, 20))
        self.assertEqual(tuple(bottom_final_frame.getpixel((80, 145))), (220, 20, 20))
        self.assertEqual(top_frame.shape, (200, 160, 3))
        self.assertEqual(bottom_frame.shape, (200, 160, 3))


if __name__ == "__main__":
    unittest.main()
