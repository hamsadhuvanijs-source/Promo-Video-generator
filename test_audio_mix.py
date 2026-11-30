
from pathlib import Path

from services.audio_generator import mix_audio_tracks


voiceover_path = "outputs/voiceover_test.mp3"

music_dir = Path("assets/music")

music_files = [
    file for file in music_dir.iterdir()
    if file.suffix.lower() in [".mp3", ".wav", ".m4a"]
]

if not Path(voiceover_path).is_file():
    raise ValueError("Generate the voiceover first.")

if not music_files:
    raise ValueError(
        "Add a royalty-free MP3, WAV or M4A file to assets/music."
    )

output = mix_audio_tracks(
    voiceover_path=voiceover_path,
    music_path=str(music_files[0]),
    total_duration=12,
    output_filename="mixed_audio_test.mp3",
    music_volume=0.12
)

print("Mixed audio created!")
print("Output:", output)
