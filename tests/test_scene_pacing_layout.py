import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from pydantic import ValidationError

from models.product import ProductInput
from models.storyboard import (
    SUPPORTED_LAYOUTS_BY_ASPECT_RATIO,
    FrameBounds,
    FrameCrop,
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
    create_palette_background,
    create_scene_clip,
    create_scene_image,
    create_scene_layers,
    get_video_dimensions,
    load_cropped_product_image,
    load_product_image,
    resolve_palette,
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
    def test_linear_three_stop_background_is_rendered_in_scene(self):
        palette = resolve_palette("modern")
        palette.update(
            background_type="linear",
            background_colors=["#FF0000", "#00FF00", "#0000FF"],
            background_angle=0,
        )
        scene = make_scene(image=None, layout="full_screen_overlay").model_dump()
        background, _ = create_scene_layers(scene, (101, 21), palette=palette)

        self.assertEqual(background.getpixel((0, 10)), (255, 0, 0))
        self.assertEqual(background.getpixel((50, 10)), (0, 255, 0))
        self.assertEqual(background.getpixel((100, 10)), (0, 0, 255))

    def test_radial_background_blends_from_center_to_outer_edge(self):
        palette = resolve_palette("modern")
        palette.update(
            background_type="radial",
            background_colors=["#FF0000", "#0000FF"],
        )
        theme = resolve_style("modern", palette=palette)
        background = create_palette_background((101, 101), theme)

        self.assertEqual(background.getpixel((50, 50)), (255, 0, 0))
        self.assertEqual(background.getpixel((0, 0)), (0, 0, 255))

    def test_full_screen_image_is_not_tinted_by_palette_background(self):
        palette = resolve_palette("modern")
        palette.update(
            background_type="linear",
            background_colors=["#FF0000", "#0000FF"],
            background_angle=0,
        )
        scene = make_scene(image="product.png", layout="full_screen_overlay").model_dump()
        with tempfile.TemporaryDirectory() as temp_dir:
            Image.new("RGB", (20, 10), (128, 128, 128)).save(Path(temp_dir) / "product.png")
            with patch("services.video_renderer.IMAGE_DIR", Path(temp_dir)):
                background, _ = create_scene_layers(scene, (101, 21), palette=palette)

        left_pixel = background.getpixel((0, 10))
        right_pixel = background.getpixel((100, 10))
        self.assertEqual(left_pixel, (128, 128, 128))
        self.assertEqual(right_pixel, (128, 128, 128))

    def test_split_image_and_text_remain_over_the_shared_background(self):
        palette = resolve_palette("modern")
        palette.update(
            background_type="linear",
            background_colors=["#FF0000", "#0000FF"],
            background_angle=0,
        )
        scene = make_scene(image="product.png", layout="split_right").model_dump()
        with tempfile.TemporaryDirectory() as temp_dir:
            Image.new("RGB", (20, 10), (0, 255, 0)).save(Path(temp_dir) / "product.png")
            with patch("services.video_renderer.IMAGE_DIR", Path(temp_dir)):
                background, text_layers = create_scene_layers(scene, (160, 90), palette=palette)

        theme = resolve_style("modern", palette=palette)
        expected_background = create_palette_background((160, 90), theme)
        self.assertEqual(background.getpixel((10, 10)), expected_background.getpixel((10, 10)))
        self.assertEqual(background.getpixel((100, 0)), expected_background.getpixel((100, 0)))
        self.assertEqual(text_layers[0].getpixel((10, 10))[3], 0)

    def test_text_backing_exists_only_over_a_full_screen_image(self):
        image_scene = make_scene(image="product.png", layout="full_screen_overlay").model_dump()
        text_only_scene = make_scene(image=None, layout="full_screen_overlay").model_dump()
        with tempfile.TemporaryDirectory() as temp_dir:
            Image.new("RGB", (20, 10), (128, 128, 128)).save(Path(temp_dir) / "product.png")
            with patch("services.video_renderer.IMAGE_DIR", Path(temp_dir)):
                _, image_text_layers = create_scene_layers(image_scene, (160, 90))
                _, plain_text_layers = create_scene_layers(text_only_scene, (160, 90))

        self.assertIsNotNone(image_text_layers[0].getbbox())
        self.assertIsNone(plain_text_layers[0].getbbox())

    def test_solid_background_uses_the_selected_color(self):
        palette = resolve_palette("modern")
        palette.update(background="#123456", background_type="solid")
        theme = resolve_style("modern", palette=palette)

        self.assertEqual(create_palette_background((20, 10), theme).getpixel((0, 0)), (18, 52, 86))

    def test_gradient_palette_rejects_invalid_stop_count(self):
        palette = resolve_palette("modern")
        palette.update(background_type="linear", background_colors=["#FF0000"])

        with self.assertRaisesRegex(ValueError, "two or three color stops"):
            resolve_style("modern", palette=palette)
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

    def test_video_resolution_dimensions_preserve_each_aspect_ratio(self):
        expected_dimensions = {
            ("16:9", "480p"): (854, 480),
            ("16:9", "720p"): (1280, 720),
            ("16:9", "1080p"): (1920, 1080),
            ("16:9", "1440p"): (2560, 1440),
            ("16:9", "2160p"): (3840, 2160),
            ("9:16", "480p"): (480, 854),
            ("9:16", "720p"): (720, 1280),
            ("9:16", "1080p"): (1080, 1920),
            ("9:16", "1440p"): (1440, 2560),
            ("9:16", "2160p"): (2160, 3840),
            ("1:1", "480p"): (480, 480),
            ("1:1", "720p"): (720, 720),
            ("1:1", "1080p"): (1080, 1080),
            ("1:1", "1440p"): (1440, 1440),
            ("1:1", "2160p"): (2160, 2160),
        }
        for selection, dimensions in expected_dimensions.items():
            with self.subTest(selection=selection):
                self.assertEqual(get_video_dimensions(*selection), dimensions)

    def test_video_resolution_dimensions_reject_unsupported_values(self):
        with self.assertRaisesRegex(ValueError, "Unsupported video resolution"):
            get_video_dimensions("16:9", "8k")
        with self.assertRaisesRegex(ValueError, "Unsupported aspect ratio"):
            get_video_dimensions("4:3", "1080p")

    def test_frame_bounds_are_validated_and_applied_by_renderer(self):
        bounds = FrameBounds(x=0.25, y=0.25, width=0.25, height=0.25)
        with self.assertRaises(ValidationError):
            FrameBounds(x=0.8, y=0.2, width=0.3, height=0.4)

        with tempfile.TemporaryDirectory() as temp_dir:
            Image.new("RGB", (20, 20), (220, 20, 20)).save(Path(temp_dir) / "product.png")
            scene = make_scene(image="product.png", layout="square_split_left").model_dump()
            scene["image_bounds"] = bounds.model_dump()
            scene["text_bounds"] = FrameBounds(x=0.7, y=0.1, width=0.25, height=0.8).model_dump()
            with patch("services.video_renderer.IMAGE_DIR", Path(temp_dir)):
                frame = create_scene_image(scene, (160, 160))

        self.assertEqual(frame.getpixel((50, 50)), (220, 20, 20))
        self.assertEqual(frame.getpixel((10, 10)), (17, 25, 39))

    def test_manual_image_resizing_fills_the_frame_bounds(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            Image.new("RGB", (20, 10), (220, 20, 20)).save(Path(temp_dir) / "product.png")
            scene = make_scene(image="product.png").model_dump()
            scene["image_bounds"] = FrameBounds(x=0, y=0, width=0.5, height=1).model_dump()
            scene["text_bounds"] = FrameBounds(x=0.5, y=0, width=0.5, height=1).model_dump()
            scene["image_stretch"] = True
            with patch("services.video_renderer.IMAGE_DIR", Path(temp_dir)):
                frame = create_scene_image(scene, (100, 100))

        self.assertEqual(frame.getpixel((25, 5)), (220, 20, 20))

    def test_frame_crop_is_validated_and_applied_by_renderer(self):
        with self.assertRaises(ValidationError):
            Scene(
                **{
                    **make_scene().model_dump(),
                    "image_crop": {"x": 0.4, "y": 0.2, "width": 0.7, "height": 0.5},
                }
            )
        self.assertEqual(
            FrameCrop.model_validate({"zoom": 2, "x": 1, "y": -1}).model_dump(),
            {"x": 0.5, "y": 0.0, "width": 0.5, "height": 0.5},
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            image = Image.new("RGB", (20, 10))
            for x in range(20):
                color = (220, 20, 20) if x < 10 else (20, 20, 220)
                for y in range(10):
                    image.putpixel((x, y), color)
            image.save(Path(temp_dir) / "product.png")
            with patch("services.video_renderer.IMAGE_DIR", Path(temp_dir)):
                left_crop = load_cropped_product_image(
                    "product.png",
                    (10, 10),
                    {"x": 0, "y": 0.25, "width": 0.5, "height": 0.5},
                )
                right_crop = load_cropped_product_image(
                    "product.png",
                    (10, 10),
                    {"x": 0.5, "y": 0.25, "width": 0.5, "height": 0.5},
                )
                scene = make_scene(image="product.png", layout="split_right").model_dump()
                scene["image_bounds"] = FrameBounds(x=0.5, y=0, width=0.5, height=1).model_dump()
                scene["text_bounds"] = FrameBounds(x=0, y=0, width=0.5, height=1).model_dump()
                scene["image_crop"] = {"x": 0.5, "y": 0.25, "width": 0.5, "height": 0.5}
                rendered_frame = create_scene_image(scene, (20, 20))

        self.assertEqual(left_crop.getpixel((5, 5)), (220, 20, 20))
        self.assertEqual(right_crop.getpixel((5, 5)), (20, 20, 220))
        rendered_pixel = rendered_frame.getpixel((15, 10))
        self.assertGreater(rendered_pixel[2], rendered_pixel[0] * 2)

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

    def test_contain_fit_can_leave_padding_transparent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            Image.new("RGB", (20, 10), (220, 20, 20)).save(Path(temp_dir) / "product.png")
            with patch("services.video_renderer.IMAGE_DIR", Path(temp_dir)):
                image = load_product_image("product.png", (100, 100), fit="contain", background=None)
                cropped_image = load_cropped_product_image(
                    "product.png",
                    (100, 100),
                    {"x": 0, "y": 0, "width": 1, "height": 1},
                    fit="contain",
                    background=None,
                )

        for panel in (image, cropped_image):
            self.assertEqual(panel.mode, "RGBA")
            self.assertEqual(panel.getpixel((50, 5))[3], 0)
            self.assertEqual(panel.getpixel((50, 50))[3], 255)

    def test_stretch_fit_fills_the_frame_without_transparent_padding(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            Image.new("RGB", (20, 10), (220, 20, 20)).save(Path(temp_dir) / "product.png")
            with patch("services.video_renderer.IMAGE_DIR", Path(temp_dir)):
                image = load_product_image("product.png", (100, 100), fit="stretch", background=None)

        self.assertEqual(image.mode, "RGB")
        self.assertEqual(image.size, (100, 100))
        self.assertEqual(image.getpixel((50, 5)), (220, 20, 20))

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
