
import asyncio

from services.audio_generator import generate_voiceover


# Temporary storyboard for testing
test_storyboard = {
    "product_name": "Wireless Headphones",
    "total_duration_seconds": 12,
    "scenes": [
        {
            "duration_seconds": 4,
            "narration": "Experience better sound."
        },
        {
            "duration_seconds": 4,
            "narration": "Focus on what matters with noise cancellation."
        },
        {
            "duration_seconds": 4,
            "narration": "Enjoy comfortable wireless connectivity."
        }
    ]
}


async def main():
    output = await generate_voiceover(
        storyboard=test_storyboard,
        output_filename="voiceover_test.mp3"
    )

    print("Test completed!")
    print("Voiceover saved at:", output)


if __name__ == "__main__":
    asyncio.run(main())
