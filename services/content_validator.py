"""Duration-aware product-content and storyboard preflight validation.

Narration policy:
- Repair overlong narration per scene.
- Repair the complete storyboard if its total narration is too long.
- Fall back locally if Gemini is unavailable or returns invalid output.
- Do not reject a video merely because narration is shorter than an estimated
  minimum; music and visuals can occupy the remaining video time.
"""

import json
import math
import re


_WORD_PATTERN = re.compile(r"\b[\w]+(?:['’-][\w]+)*\b")


def _words(value: str) -> list[str]:
    """Filter common words when analysing distinct product information."""
    ignored = {
        "the", "and", "for", "with", "that", "this", "from", "into",
        "your", "you", "our", "are", "is", "of", "to", "a", "an",
        "in", "on", "by", "it", "its", "as", "at", "be", "can",
        "will", "has", "have", "designed", "helps"
    }
    return [
        word.lower()
        for word in re.findall(r"[A-Za-z0-9][A-Za-z0-9'/-]*", value or "")
        if len(word) > 2 and word.lower() not in ignored
    ]


def _spoken_tokens(value: str) -> list[str]:
    """Count every spoken token, including short words."""
    return _WORD_PATTERN.findall(value or "")


def _spoken_word_count(value: str) -> int:
    return len(_spoken_tokens(value))


def _get_value(scene, key, default=None):
    if isinstance(scene, dict):
        return scene.get(key, default)
    return getattr(scene, key, default)


def _set_value(scene, key, value):
    if isinstance(scene, dict):
        scene[key] = value
    else:
        setattr(scene, key, value)


def _get_scenes(storyboard):
    if hasattr(storyboard, "scenes"):
        return storyboard.scenes
    return storyboard.get("scenes", [])


def _get_total_duration(storyboard) -> float:
    if hasattr(storyboard, "total_duration_seconds"):
        return float(storyboard.total_duration_seconds)
    return float(storyboard.get("total_duration_seconds", 0))


def _max_narration_words(duration: float) -> int:
    """Per-scene safety limit; the storyboard-wide limit is stricter."""
    return max(4, math.floor(max(0.0, duration) * 2.4))


def _max_total_narration_words(total_duration: float, scene_count: int) -> int:
    """Keep narration below the previous 88% hard limit with a safety margin.

    At an estimated 2.2 spoken words/second, an 82% target leaves time for
    natural pauses and prevents narration from filling the entire video.
    """
    estimated_budget = math.floor(max(0.0, total_duration) * 2.2 * 0.82)
    return max(0, estimated_budget)


def _extract_json_object(response) -> dict | None:
    """Parse a JSON object, including a response wrapped in Markdown fences."""
    if response is None:
        return None

    text = str(response).strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)

    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except (json.JSONDecodeError, TypeError):
        # Recover a JSON object if the model added a small amount of surrounding text.
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            try:
                data = json.loads(text[start:end + 1])
                return data if isinstance(data, dict) else None
            except (json.JSONDecodeError, TypeError):
                return None
    return None


def _extract_repaired_narration(response) -> str:
    data = _extract_json_object(response)
    if data and isinstance(data.get("narration"), str):
        return data["narration"].strip()
    return ""


def _clean_sentence(text: str) -> str:
    text = (text or "").strip().rstrip(" ,;:-")
    if text and text[-1] not in ".!?":
        text += "."
    return text


def _fallback_shorten_narration(narration: str, max_words: int) -> str:
    """Shorten at a word boundary without adding or inventing claims."""
    tokens = _spoken_tokens(narration)
    if len(tokens) <= max_words:
        return _clean_sentence(narration)

    if max_words <= 0:
        return ""

    # Keep the prefix, then prefer ending at the last complete sentence boundary.
    prefix = " ".join(tokens[:max_words])
    original_prefix = (narration or "").split()
    # Preserve original punctuation/capitalisation where possible.
    kept = " ".join(original_prefix[:max_words]).rstrip(" ,;:-")
    if _spoken_word_count(kept) > max_words:
        kept = prefix
    return _clean_sentence(kept)


def _call_gemini(generate_content_fn, prompt: str) -> str:
    response = generate_content_fn(
        prompt,
        response_mime_type="application/json"
    )
    return str(response or "")


def _repair_one_scene(
    scene,
    index: int,
    product,
    generate_content_fn,
    max_attempts: int
) -> dict | None:
    duration = float(_get_value(scene, "duration_seconds", 0) or 0)
    narration = str(_get_value(scene, "narration", "") or "").strip()

    if duration <= 0 or not narration:
        return None

    limit = _max_narration_words(duration)
    original_count = _spoken_word_count(narration)
    if original_count <= limit:
        return None

    title = _get_value(scene, "title", "")
    caption = _get_value(scene, "caption", "")
    points = _get_value(scene, "points", []) or []
    repaired_by = "fallback"

    for attempt in range(max(0, int(max_attempts))):
        prompt = f"""
You are editing narration for one scene in a product promotional video.

Rewrite ONLY the narration. Return valid JSON and nothing else.

Product name: {getattr(product, "product_name", "")}
Scene title: {title}
Scene caption: {caption}
Supporting points: {json.dumps(points, ensure_ascii=False)}
Current narration: {narration}
Scene duration: {duration:.1f} seconds

Rules:
- Maximum {limit} spoken words, counting short words too.
- Use a natural, complete sentence.
- Preserve the most important supported meaning.
- Use only facts in the supplied scene information.
- Do not invent features, specifications, benefits, or claims.
- Do not repeat the title unnecessarily.
- Return exactly this JSON shape:
{{"narration": "Revised narration"}}
"""
        try:
            candidate = _extract_repaired_narration(
                _call_gemini(generate_content_fn, prompt)
            )
            if candidate and _spoken_word_count(candidate) <= limit:
                narration = candidate
                repaired_by = "gemini"
                break
        except Exception as error:
            print(
                f"Scene {index} narration repair attempt {attempt + 1} "
                f"failed; using fallback if necessary: {error}"
            )

    if _spoken_word_count(narration) > limit:
        narration = _fallback_shorten_narration(narration, limit)

    _set_value(scene, "narration", narration)
    return {
        "scene": index,
        "original_words": original_count,
        "final_words": _spoken_word_count(narration),
        "limit": limit,
        "repaired_by": repaired_by,
    }


def _parse_storyboard_narrations(response, expected_count: int) -> list[str] | None:
    data = _extract_json_object(response)
    if not data or not isinstance(data.get("scenes"), list):
        return None

    items = data["scenes"]
    if len(items) != expected_count:
        return None

    narrations = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("narration"), str):
            return None
        narrations.append(item["narration"].strip())
    return narrations


def _fallback_fit_total_budget(scenes, total_budget: int) -> list[dict]:
    """Trim the longest scene narrations until the total budget is satisfied."""
    current = [
        str(_get_value(scene, "narration", "") or "").strip()
        for scene in scenes
    ]
    counts = [_spoken_word_count(item) for item in current]
    total = sum(counts)

    while total > total_budget:
        candidates = [i for i, count in enumerate(counts) if count > 1]
        if not candidates:
            # If there are more non-empty scenes than the budget, some scenes
            # may have to become silent; visuals/music still remain.
            candidates = [i for i, count in enumerate(counts) if count > 0]
        if not candidates:
            break

        index = max(candidates, key=lambda i: counts[i])
        new_count = counts[index] - 1
        current[index] = _fallback_shorten_narration(current[index], new_count)
        counts[index] = _spoken_word_count(current[index])
        total = sum(counts)

    for scene, narration in zip(scenes, current):
        _set_value(scene, "narration", narration)

    return [
        {
            "scene": index + 1,
            "final_words": counts[index],
        }
        for index in range(len(scenes))
    ]


def _repair_total_narration(
    scenes,
    total_duration: float,
    product,
    generate_content_fn,
    max_attempts: int
) -> dict:
    total_words = sum(
        _spoken_word_count(_get_value(scene, "narration", "") or "")
        for scene in scenes
    )
    budget = _max_total_narration_words(total_duration, len(scenes))

    if total_words <= budget:
        return {
            "total_repaired": False,
            "original_total_words": total_words,
            "final_total_words": total_words,
            "total_word_budget": budget,
            "repaired_by": "not_required",
        }

    scene_context = []
    for index, scene in enumerate(scenes, start=1):
        scene_context.append({
            "scene": index,
            "duration_seconds": float(_get_value(scene, "duration_seconds", 0) or 0),
            "title": _get_value(scene, "title", ""),
            "caption": _get_value(scene, "caption", ""),
            "points": _get_value(scene, "points", []) or [],
            "narration": _get_value(scene, "narration", "") or "",
        })

    repaired_by = "fallback"

    for attempt in range(max(0, int(max_attempts))):
        prompt = f"""
You are editing the complete narration for a product promotional video.

The video duration is exactly {total_duration:.1f} seconds.
The complete narration must contain no more than {budget} spoken words.

Product name: {getattr(product, "product_name", "")}
Product description: {getattr(product, "description", "")}
Product features: {json.dumps(getattr(product, "features", []) or [], ensure_ascii=False)}

SCENES:
{json.dumps(scene_context, ensure_ascii=False)}

Rewrite the narration across the scenes so it fits the total word budget.
Rules:
- Return exactly {len(scenes)} scene entries, in the same order.
- Preserve the scene count, scene order, and scene timing.
- Change ONLY narration; do not modify titles, captions, points, images, or transitions.
- Keep each narration relevant to its own scene.
- Preserve the most important product facts and avoid repeating the same fact.
- Use only facts in the supplied product and scene information.
- Do not invent product claims, features, or specifications.
- Use natural, complete, concise sentences.
- Total across ALL scenes: at most {budget} spoken words.
- Return ONLY valid JSON in this format:
{{"scenes": [{{"narration": "Scene 1 narration"}}, {{"narration": "Scene 2 narration"}}]}}
"""
        try:
            candidates = _parse_storyboard_narrations(
                _call_gemini(generate_content_fn, prompt),
                len(scenes)
            )
            if candidates is None:
                continue

            candidate_total = sum(_spoken_word_count(item) for item in candidates)
            per_scene_valid = all(
                _spoken_word_count(item)
                <= _max_narration_words(
                    float(_get_value(scene, "duration_seconds", 0) or 0)
                )
                for scene, item in zip(scenes, candidates)
            )
            # Do not erase narration from a scene that originally had narration.
            preserves_nonempty = all(
                not str(_get_value(scene, "narration", "") or "").strip()
                or bool(candidate)
                for scene, candidate in zip(scenes, candidates)
            )

            if (
                candidate_total <= budget
                and per_scene_valid
                and preserves_nonempty
            ):
                for scene, narration in zip(scenes, candidates):
                    _set_value(scene, "narration", narration)
                repaired_by = "gemini"
                break
        except Exception as error:
            print(
                f"Storyboard-wide narration repair attempt {attempt + 1} "
                f"failed; using fallback if necessary: {error}"
            )

    final_total = sum(
        _spoken_word_count(_get_value(scene, "narration", "") or "")
        for scene in scenes
    )

    if final_total > budget:
        _fallback_fit_total_budget(scenes, budget)

    final_total = sum(
        _spoken_word_count(_get_value(scene, "narration", "") or "")
        for scene in scenes
    )

    return {
        "total_repaired": True,
        "original_total_words": total_words,
        "final_total_words": final_total,
        "total_word_budget": budget,
        "repaired_by": repaired_by,
    }


def repair_overlong_narrations(
    storyboard,
    product,
    generate_content_fn,
    max_attempts: int = 2
) -> dict:
    """Repair both per-scene and storyboard-wide narration density."""
    scenes = _get_scenes(storyboard)
    total_duration = _get_total_duration(storyboard)

    if not scenes or total_duration <= 0:
        return {
            "repaired_scene_count": 0,
            "repairs": [],
            "total_repair": {
                "total_repaired": False,
                "reason": "No valid scenes or duration was supplied.",
            },
        }

    repaired_scenes = []
    for index, scene in enumerate(scenes, start=1):
        report = _repair_one_scene(
            scene,
            index,
            product,
            generate_content_fn,
            max_attempts,
        )
        if report:
            repaired_scenes.append(report)

    total_repair = _repair_total_narration(
        scenes,
        total_duration,
        product,
        generate_content_fn,
        max_attempts,
    )

    return {
        "repaired_scene_count": len(repaired_scenes),
        "repairs": repaired_scenes,
        "total_repair": total_repair,
    }


def _information_beats(product) -> list[str]:
    """Count distinct supplied facts, not just raw word count."""
    beats = []
    description = (getattr(product, "description", "") or "").strip()

    for sentence in re.split(r"(?<=[.!?])\s+|[;\n]+", description):
        if len(_words(sentence)) >= 5:
            beats.append(sentence.strip())

    for feature in getattr(product, "features", []) or []:
        if len(_words(feature)) >= 3:
            beats.append(feature.strip())

    unique, signatures = [], []
    for beat in beats:
        tokens = set(_words(beat))
        if not tokens:
            continue
        if any(
            len(tokens & old) / max(1, len(tokens | old)) >= 0.72
            for old in signatures
        ):
            continue
        unique.append(beat)
        signatures.append(tokens)

    return unique


def validate_content_sufficiency(product) -> dict:
    """Check whether enough distinct source information exists for the duration."""
    duration = int(product.video_duration_seconds)
    beats = _information_beats(product)

    required_beats = max(1, math.ceil(duration / 12.0))
    if duration <= 20:
        required_beats = 1

    if len(beats) < required_beats:
        missing = required_beats - len(beats)
        raise ValueError(
            f"There may not be enough distinct product information for a "
            f"{duration}-second video. I found {len(beats)} usable information "
            f"points, but approximately {required_beats} are needed. "
            f"Add {missing} more specific product details, benefits, use cases "
            f"or verified specifications. The selected video duration will "
            f"not be changed."
        )

    return {
        "valid": True,
        "duration_seconds": duration,
        "available_information_beats": len(beats),
        "recommended_information_beats": required_beats,
    }


def validate_storyboard_content(
    storyboard,
    product,
    voiceover_enabled: bool = True
) -> dict:
    """Report narration timing after repair without density-based hard failures."""
    scenes = _get_scenes(storyboard)
    total_duration = _get_total_duration(storyboard)

    if not scenes:
        raise ValueError("The generated storyboard has no scenes to validate.")

    if total_duration <= 0:
        raise ValueError("The generated storyboard has no valid total duration.")

    total_words = 0
    scene_reports = []
    per_scene_overages = []

    for index, scene in enumerate(scenes, start=1):
        duration = float(_get_value(scene, "duration_seconds", 0) or 0)
        narration = str(_get_value(scene, "narration", "") or "").strip()
        word_count = _spoken_word_count(narration)

        if duration <= 0:
            raise ValueError(f"Scene {index} has no usable time allocation.")

        if voiceover_enabled:
            total_words += word_count
            scene_limit = _max_narration_words(duration)
            if word_count > scene_limit:
                per_scene_overages.append({
                    "scene": index,
                    "word_count": word_count,
                    "recommended_max": scene_limit,
                })

        scene_reports.append({
            "scene": index,
            "duration_seconds": round(duration, 2),
            "narration_words": word_count,
        })

    estimated_speech_seconds = (
        round(total_words / 2.2, 2) if voiceover_enabled else 0.0
    )
    density_ratio = (
        estimated_speech_seconds / total_duration
        if voiceover_enabled and total_duration > 0
        else 0.0
    )

    # Density is now diagnostic information, not a reason to reject generation.
    # Over-dense narration is repaired before this function is called. Sparse
    # narration is acceptable because music and visuals can fill the timeline.
    return {
        "valid": True,
        "duration_seconds": total_duration,
        "narration_word_count": total_words,
        "estimated_speech_seconds": estimated_speech_seconds,
        "estimated_density_ratio": round(density_ratio, 3),
        "per_scene_overages": per_scene_overages,
        "scene_checks": scene_reports,
    }
