"""English translations and readable sentence-aligned subtitle pages."""

import json
import hashlib
import re
from dataclasses import replace

from moviepy.editor import concatenate_videoclips, ImageClip
import numpy as np

from gemini_engine import GeminiEngine, _clean_json, _generate_with_retry


def translate_captions(audios, engine=None, cache_dir=None):
    """Translate in batches; never silently display Tamil as English captions."""
    engine = engine or GeminiEngine()
    for start in range(0, len(audios), 40):
        batch = audios[start:start + 40]
        source = [{"id": start + i, "text": a.sentence} for i, a in enumerate(batch)]
        cache_path = None
        if cache_dir is not None:
            cache_dir.mkdir(parents=True, exist_ok=True)
            key = hashlib.sha256(json.dumps([engine.model_name, source],
                                           ensure_ascii=False).encode()).hexdigest()
            cache_path = cache_dir / f"{key}.json"
        prompt = (
            "Translate these spoken Tamil-English sentences into natural concise English "
            "subtitles. Preserve meaning, names, humour and uncertainty; do not add facts. "
            "Return ONLY a JSON array of objects with the identical id and an English text. "
            "Keep every entry, in order. No Tamil script. No markdown.\n"
            + json.dumps(source, ensure_ascii=False)
        )
        if cache_path is not None and cache_path.exists():
            output = json.loads(cache_path.read_text(encoding="utf-8"))
        else:
            output = json.loads(_clean_json(_generate_with_retry(
                engine.client, engine.model_name, prompt, fallback_models=engine.fallback_models)))
        if not isinstance(output, list) or len(output) != len(batch):
            raise ValueError("English caption translation count mismatch")
        for item, original, sa in zip(output, source, batch):
            text = item.get("text", "")
            if (item.get("id") != original["id"] or not isinstance(text, str)
                    or not text.strip() or re.search(r"[\u0b80-\u0bff]", text)):
                raise ValueError("Invalid English caption translation")
            sa.subtitle = text.strip()
        if cache_path is not None:
            cache_path.write_text(json.dumps(output, ensure_ascii=False), encoding="utf-8")


def caption_pages(sa, max_words=9):
    """Approximate phrase timing within a measured sentence; no word-sync claim."""
    if not sa.subtitle:
        raise ValueError("English subtitles are missing")
    words = sa.subtitle.split()
    pages = [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)]
    weights = [len(page.split()) for page in pages]
    return [(page, sa.duration_s * weight / len(words) +
             (sa.gap_after_s if i == len(pages) - 1 else 0))
            for i, (page, weight) in enumerate(zip(pages, weights))]


def caption_clip(sa, draw_overlay):
    clips = []
    for text, duration in caption_pages(sa):
        overlay = draw_overlay(replace(sa, sentence=text))
        clips.append(ImageClip(np.array(overlay), transparent=True).set_duration(duration))
    return concatenate_videoclips(clips, method="compose")


def write_srt(audios, path, offset=0.0, max_words=9):
    def timestamp(value):
        ms = round(value * 1000)
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    entries, cursor = [], offset
    for sa in audios:
        for text, duration in caption_pages(sa, max_words=max_words):
            entries.append(f"{len(entries)+1}\n{timestamp(cursor)} --> "
                           f"{timestamp(cursor+duration)}\n{text}\n")
            cursor += duration
    path.write_text("\n".join(entries), encoding="utf-8")
