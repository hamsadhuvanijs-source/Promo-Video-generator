
from models.storyboard import Scene, Storyboard
from services.storyboard_validator import validate_storyboard


# Use an image that already exists in assets/images
import os

images = os.listdir("assets/images")

if not images:
    raise Exception("Upload at least one image before testing.")

test_image = images[0]


storyboard = Storyboard(
    product_name="Test Product",
    total_duration_seconds=10,
    scenes=[
        Scene(
            duration_seconds=4,
            image_filename=test_image,
            layout="full_screen_overlay",
            title="Introducing the Product",
            caption="Designed for everyday use.",
            text_position="center",
            animation="fade",
            narration="Introducing our latest product."
        ),
        Scene(
            duration_seconds=6,
            image_filename=test_image,
            layout="split_left",
            title="Discover the Features",
            caption="A smarter way to get things done.",
            text_position="bottom_right",
            animation="zoom_in",
            narration="Discover the features that make it special."
        )
    ]
)


result = validate_storyboard(
    storyboard,
    requested_duration=10,
    available_images=images
)

print(result)
