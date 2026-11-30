
from pathlib import Path
from services.video_renderer import render_video

image_dir = Path("assets/images")

images = [
    file.name
    for file in image_dir.iterdir()
    if file.suffix.lower() in [".jpg", ".jpeg", ".png", ".webp"]
]

if not images:
    raise ValueError("No uploaded images found.")

test_storyboard = {
    "product_name": "Wireless Headphones",
    "total_duration_seconds": 12,
    "scenes": [
        {
            "duration_seconds": 4,
            "image_filename": images[0],
            "layout": "full_screen_overlay",
            "title": "Experience Better Sound",
            "caption": "Designed for everyday listening.",
            "text_position": "center",
            "animation": "zoom_in",
            "narration": "Experience better sound."
        },
        {
            "duration_seconds": 4,
            "image_filename": images[0],
            "layout": "split_left",
            "title": "Powerful Noise Cancellation",
            "caption": "Focus on what matters.",
            "text_position": "center",
            "animation": "slide_left",
            "narration": "Focus on what matters with noise cancellation."
        },
        {
            "duration_seconds": 4,
            "image_filename": images[0],
            "layout": "split_right",
            "title": "Ready for Every Day",
            "caption": "Comfortable wireless connectivity.",
            "text_position": "center",
            "animation": "fade",
            "narration": "Enjoy comfortable wireless connectivity."
        }
    ]
}

output = render_video(
    storyboard=test_storyboard,
    aspect_ratio="16:9",
    output_filename="complete_product_video.mp4",
    audio_path="outputs/mixed_audio_test.mp3"
)

print("Complete promotional video generated!")
print("Output:", output)