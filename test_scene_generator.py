

from models.product import ProductInput
from services.scene_generator import build_storyboard_prompt


product = ProductInput(
    product_name="Wireless Headphones",
    description="Comfortable wireless headphones for everyday listening.",
    features=[
        "Noise cancellation",
        "Long battery life",
        "Bluetooth connectivity",
        "Lightweight design"
    ],
    target_audience="Music lovers and professionals",
    video_duration_seconds=20,
    video_style="Modern",
    aspect_ratio="16:9",
    tone="Professional",
    call_to_action="Shop Now",
    background_music=True,
    voiceover=True
)


images = [
    "headphones_front.jpg",
    "headphones_side.jpg",
    "headphones_case.jpg"
]


prompt = build_storyboard_prompt(product, images)

print("Prompt generated successfully!")
print("Product included:", "Wireless Headphones" in prompt)
print("Image filenames included:", all(
    image in prompt for image in images
))
print("Duration-based scene count:", "EXACTLY 3 scenes" in prompt)
print("\nPrompt preview:\n")
print(prompt[:1000])
