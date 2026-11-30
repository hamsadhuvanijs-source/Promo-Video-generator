import asyncio
import math
import re
import uuid
from pathlib import Path
from typing import Callable

import edge_tts
from moviepy import afx, AudioFileClip, CompositeAudioClip, concatenate_audioclips

from services.content_validator import _fallback_shorten_narration, _spoken_word_count
from services.llm_manager import generate_content

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = BASE_DIR / "outputs"
TEMP_AUDIO_DIR = OUTPUT_DIR / "temp_audio"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
TEMP_AUDIO_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_VOICE = "en-US-AriaNeural"
# We deliberately cap speed-up to avoid making speech unpleasantly fast.
TTS_RATES = ("+0%", "+10%", "+20%")
MAX_REWRITE_ATTEMPTS = 2
NARRATION_TARGET_RATIO = 0.96


TONE_PITCH = {
    "professional": "+0Hz",
    "friendly": "+3Hz",
    "persuasive": "+1Hz",
    "exciting": "+8Hz",
    "informative": "-2Hz",
}


def resolve_tone_pitch(tone: str) -> str:
    value = (tone or "professional").strip().lower()
    for name, pitch in TONE_PITCH.items():
        if name in value:
            return pitch
    return "+0Hz"


async def generate_scene_audio(narration: str, output_path: Path,
                               voice: str = DEFAULT_VOICE, rate: str = "+0%",
                               pitch: str = "+0Hz"):
    communicate = edge_tts.Communicate(
        text=narration, voice=voice, rate=rate, pitch=pitch
    )
    await communicate.save(str(output_path))


def _clean_rewritten_text(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:text)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^(narration|rewritten narration)\s*:\s*", "", text, flags=re.IGNORECASE)
    return text.strip().strip('"')


def _shorten_narration(narration: str, scene: dict, seconds_available: float,
                       tone: str = "Professional") -> str:
    prompt = f"""
Rewrite this product-video voiceover line so it fits naturally into {seconds_available:.2f} seconds.
Selected tone: {tone}.
Scene title: {scene.get('title', '')}
Scene caption: {scene.get('caption', '')}
Original narration: {narration}

Return only the rewritten spoken sentence(s), with no labels or quotation marks.
Keep the key product fact and meaning. Do not add any new claims.
Use fewer words rather than unnaturally fast speech. Aim for approximately
{max(3, int(seconds_available * 2.0))} words or fewer. It must sound natural aloud.
"""
    rewritten = _clean_rewritten_text(generate_content(prompt))
    return rewritten or narration


async def _make_fitting_scene_audio(scene: dict, index: int, voice: str,
                                   tone: str, temp_paths: list[Path]) -> tuple[Path | None, float]:
    duration = float(scene["duration_seconds"])
    target_duration = duration * NARRATION_TARGET_RATIO
    narration = (scene.get("narration") or "").strip()
    if not narration:
        print(f"Scene {index} has no narration; skipping its voiceover.")
        return None, 0.0

    last_measured = None
    tone_pitch = resolve_tone_pitch(tone)

    async def try_narration(candidate: str):
        nonlocal last_measured
        for rate in TTS_RATES:
            path = TEMP_AUDIO_DIR / f"scene_{index}_{uuid.uuid4().hex}.mp3"
            temp_paths.append(path)
            await generate_scene_audio(
                candidate, path, voice=voice, rate=rate, pitch=tone_pitch
            )
            clip = AudioFileClip(str(path))
            try:
                measured = float(clip.duration)
            finally:
                clip.close()
            last_measured = measured
            if measured <= target_duration:
                scene["narration"] = candidate
                return path, measured
            path.unlink(missing_ok=True)
            print(
                f"Scene {index}: narration is {measured:.2f}s for a "
                f"{duration:.2f}s scene at {rate}; trying a shorter line."
            )
        return None

    for rewrite_attempt in range(MAX_REWRITE_ATTEMPTS + 1):
        result = await try_narration(narration)
        if result is not None:
            return result

        if scene.get("is_call_to_action"):
            print(
                f"Scene {index} call-to-action narration does not fit its "
                f"{duration:.2f}s allocation; preserving the wording and skipping "
                "its voiceover."
            )
            return None, 0.0

        if rewrite_attempt < MAX_REWRITE_ATTEMPTS:
            try:
                rewritten = _shorten_narration(
                    narration, scene, target_duration, tone=tone
                )
            except Exception as error:
                print(
                    f"Scene {index} automatic narration rewrite failed; "
                    f"using local shortening fallback: {error}"
                )
                rewritten = narration
            if rewritten and rewritten != narration:
                narration = rewritten

    while _spoken_word_count(narration) > 1 and last_measured:
        word_count = _spoken_word_count(narration)
        target_word_count = max(
            1,
            min(
                word_count - 1,
                math.floor(word_count * target_duration / last_measured * 0.85),
            ),
        )
        shortened = _fallback_shorten_narration(narration, target_word_count)
        if shortened == narration:
            shortened = _fallback_shorten_narration(narration, word_count - 1)
        narration = shortened
        result = await try_narration(narration)
        if result is not None:
            return result

    print(
        f"Scene {index} narration could not fit its {duration:.2f}s allocation "
        "after automatic shortening; skipping its voiceover."
    )
    return None, 0.0


async def generate_voiceover(storyboard: dict, output_filename: str = "voiceover.mp3",
                             voice: str = DEFAULT_VOICE, tone: str = "Professional",
                             progress_callback: Callable[[int, int], None] | None = None):
    """Preflight every scene's real TTS duration, then assemble exact-length voiceover.

    No scene or overall video duration is extended. Any narration correction happens
    before the final video renderer is called.
    """
    scenes = storyboard.get("scenes") or []
    if not scenes:
        raise ValueError("Storyboard contains no scenes.")
    total_duration = float(storyboard["total_duration_seconds"])
    if total_duration <= 0 or not math.isfinite(total_duration):
        raise ValueError("Storyboard has an invalid total duration.")
    if abs(sum(float(s["duration_seconds"]) for s in scenes) - total_duration) > 0.01:
        raise ValueError("Scene durations do not add up to the selected video duration.")

    temp_paths: list[Path] = []
    clips = []
    final_audio = None
    try:
        start = 0.0
        for index, scene in enumerate(scenes, start=1):
            path, _ = await _make_fitting_scene_audio(
                scene, index, voice, tone, temp_paths
            )
            if path is not None:
                clip = AudioFileClip(str(path)).with_start(start)
                clips.append(clip)
            start += float(scene["duration_seconds"])
            if progress_callback:
                progress_callback(index, len(scenes))

        if not clips:
            return None

        final_audio = CompositeAudioClip(clips).with_duration(total_duration)
        output_path = OUTPUT_DIR / output_filename
        final_audio.write_audiofile(
            str(output_path), fps=44100, codec="libmp3lame", logger=None
        )
        return str(output_path)
    finally:
        if final_audio:
            final_audio.close()
        for clip in clips:
            clip.close()
        for path in temp_paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass


def mix_audio_tracks(voiceover_path: str | None, music_path: str | None,
                     total_duration: float, output_filename: str = "final_audio.wav",
                     music_volume: float = 0.12):
    if total_duration <= 0 or not math.isfinite(total_duration):
        raise ValueError("Audio mix duration must be positive and finite.")
    if not math.isfinite(music_volume):
        raise ValueError("Music volume must be finite.")
    if music_volume < 0:
        raise ValueError("Music volume cannot be negative.")

    audio_layers = []
    owned_clips = []
    final_audio = None
    try:
        if voiceover_path:
            voiceover = AudioFileClip(str(voiceover_path))
            owned_clips.append(voiceover)
            if voiceover.duration + 0.03 < total_duration:
                raise ValueError("Generated voiceover is shorter than the selected video duration.")
            audio_layers.append(voiceover.subclipped(0, total_duration))

        if music_path:
            music = AudioFileClip(str(music_path))
            owned_clips.append(music)
            if music.duration <= 0:
                raise ValueError("Background music file is empty.")
            repeat_count = max(1, math.ceil(total_duration / music.duration))
            repeated = concatenate_audioclips([music] * repeat_count).subclipped(0, total_duration)
            repeated = repeated.with_volume_scaled(music_volume)
            fade_duration = min(2.0, total_duration / 4.0)
            repeated = repeated.with_effects([
                afx.AudioFadeIn(fade_duration),
                afx.AudioFadeOut(fade_duration),
            ])
            audio_layers.append(repeated)
            owned_clips.append(repeated)

        if not audio_layers:
            raise ValueError("No audio tracks were provided.")
        final_audio = CompositeAudioClip(audio_layers).with_duration(total_duration)
        output_path = OUTPUT_DIR / output_filename
        suffix = output_path.suffix.lower()
        if suffix == ".mp3":
            codec = "libmp3lame"
        elif suffix == ".wav":
            codec = "pcm_s16le"
        else:
            codec = "aac"
        final_audio.write_audiofile(
            str(output_path), fps=44100, codec=codec, logger=None
        )
        return str(output_path)
    finally:
        if final_audio:
            final_audio.close()
        for clip in reversed(owned_clips):
            try:
                clip.close()
            except Exception:
                pass
