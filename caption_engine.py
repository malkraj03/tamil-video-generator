"""English translations and readable sentence-aligned subtitle pages."""

import json
import hashlib
import logging
import re
import subprocess
import unicodedata
from dataclasses import replace
from difflib import SequenceMatcher

from google.genai import types

from moviepy.editor import concatenate_videoclips, ImageClip
import numpy as np

from gemini_engine import GeminiEngine, _clean_json, _generate_with_retry


def _checked_texts(output, source):
    if not isinstance(output, list) or len(output) != len(source):
        raise ValueError("English caption translation count mismatch")
    texts = []
    for item, original in zip(output, source):
        text = item.get("text") if isinstance(item, dict) else None
        if (not isinstance(text, str) or item.get("id") != original["id"]
                or not text.strip() or re.search(r"[\u0b80-\u0bff]", text)):
            raise ValueError("Invalid English caption translation")
        texts.append(text.strip())
    return texts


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
        texts = None
        if cache_path is not None and cache_path.exists():
            try:
                texts = _checked_texts(json.loads(cache_path.read_text(encoding="utf-8")), source)
            except (ValueError, OSError):
                logging.getLogger(__name__).warning("Ignoring invalid translation cache")
        if texts is None:
            def validate_response(raw):
                _checked_texts(json.loads(_clean_json(raw)), source)
            output = json.loads(_clean_json(_generate_with_retry(
                engine.client, engine.model_name, prompt, fallback_models=engine.fallback_models,
                route_kind="captions", validate_response=validate_response)))
            texts = _checked_texts(output, source)
            if cache_path is not None:
                try:
                    tmp = cache_path.with_suffix(".tmp")
                    tmp.write_text(json.dumps(output, ensure_ascii=False), encoding="utf-8")
                    tmp.replace(cache_path)
                except OSError:
                    logging.getLogger(__name__).warning("Cannot cache validated captions; continuing")
        for sa, text in zip(batch, texts):
            sa.subtitle = text


def _aligned_cues(raw, sa):
    cues = json.loads(_clean_json(raw))
    end = 0
    if not isinstance(cues, list) or not cues:
        raise ValueError("Missing recorded speech transcript")
    for cue in cues:
        a, b = cue["start"], cue["end"]
        if not (type(a) in (float, int) and type(b) in (float, int) and end <= a < b <= sa.duration_s + .03 and a < sa.duration_s
                and all(isinstance(cue[k], str) and cue[k].strip() for k in ("text", "en"))
                and len(cue["text"].split()) <= 8 and not re.search(r"[\u0b80-\u0bff]", cue["en"])):
            raise ValueError("Unusable recognition timing or caption")
        cue["end"] = end = min(b, sa.duration_s)
    def words(s):
        return "".join(c for c in unicodedata.normalize("NFC", s.casefold())
                       if unicodedata.category(c)[0] in "LMN")
    heard = " ".join(c["text"] for c in cues)
    if (not re.search(r"[\u0b80-\u0bff]", heard) and re.search(r"[\u0b80-\u0bff]", sa.sentence)
            or re.findall(r"\d+", sa.sentence) != re.findall(r"\d+", heard)
            or SequenceMatcher(None, words(sa.sentence), words(heard), autojunk=False).ratio() < .92):
        raise ValueError("Recorded speech disagrees with approved narration")
    return cues


def transcribe_voice(audios, engine=None, cache_dir=None, repair=None):
    engine = engine or GeminiEngine()
    for sa in audios:
        try:
            _transcribe_one(sa, engine, cache_dir)
        except ValueError:
            if not repair:
                raise
            repair(sa)
            _transcribe_one(sa, engine, cache_dir)


def _transcribe_one(sa, engine, cache_dir):
    audio = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(sa.audio_path), "-vn",
        "-ac", "1", "-ar", "24000", "-f", "mp3", "-"], timeout=120)
    key = hashlib.sha256(b"spoken-cues-v1" + audio + sa.sentence.encode()).hexdigest()
    cached = cache_dir / (key + ".json") if cache_dir else None
    if cached and cached.exists():
        try:
            sa.spoken_cues = _aligned_cues(cached.read_text(), sa)
            return
        except (ValueError, KeyError, TypeError):
            pass
    prompt = ("Transcribe the actual speech in this recording, never guess missing words. Tamil in Tamil "
              "script, English terms in Latin. Keep names together. Return JSON array of short phrases "
              "(1-6 words each), each with start and end in decimal seconds relative to this clip, text "
              "verbatim, and en (English translation). Exclude silence; do not paraphrase the transcript.")
    raw = _generate_with_retry(engine.client, engine.model_name,
        [prompt, types.Part.from_bytes(data=audio, mime_type="audio/mpeg")],
        fallback_models=engine.fallback_models, route_kind="spoken_captions",
        validate_response=lambda raw: _aligned_cues(raw, sa))
    sa.spoken_cues = _aligned_cues(raw, sa)
    if cached:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(sa.spoken_cues, ensure_ascii=False), encoding="utf-8")


def caption_pages(sa, max_words=9, english=False):
    """Approximate phrase timing within a measured sentence; no word-sync claim."""
    if sa.spoken_cues:
        pages, cursor = [], 0
        for cue in sa.spoken_cues:
            if cue["start"] > cursor:
                pages.append(("", cue["start"] - cursor))
            pages.append((cue["en" if english else "text"], cue["end"] - cue["start"]))
            cursor = cue["end"]
        if sa.clip_duration_s > cursor:
            pages.append(("", sa.clip_duration_s - cursor))
        return pages
    if not sa.subtitle:
        raise ValueError("English subtitles are missing")
    words = sa.subtitle.split()
    if max_words < 1:
        raise ValueError("Caption word limit must be positive")
    pages, start = [], 0
    while start < len(words):
        end = min(start + max_words, len(words))
        # Prefer a finished thought to an arbitrary cut in the next sentence.
        for idx in range(end - 1, start + 1, -1):
            if words[idx].rstrip("\"'”’").endswith((".", "?", "!", ";", ":", ",")):
                end = idx + 1
                break
        pages.append(" ".join(words[start:end]))
        start = end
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
        for text, duration in caption_pages(sa, max_words=max_words, english=path.name.endswith(".en.srt")):
            if text:
                entries.append(f"{len(entries)+1}\n{timestamp(cursor)} --> "
                               f"{timestamp(cursor+duration)}\n{text}\n")
            cursor += duration
    path.write_text("\n".join(entries), encoding="utf-8")
