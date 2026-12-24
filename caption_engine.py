"""English translations and readable sentence-aligned subtitle pages."""

import json
import hashlib
import logging
import os
import re
import subprocess
from dataclasses import replace

from google.genai import types

from moviepy.editor import CompositeVideoClip, ImageClip
import numpy as np
from pydub import AudioSegment
from pydub.silence import detect_silence

import campaign
from gemini_engine import GeminiEngine, _clean_json, _generate_with_retry
from release_diagnostics import record
from production_budget import BudgetHold
from resilience import RejectedOutput, WaitingForProvider
from speech_verification import comparison, independent_transcript, spoken_tokens, tokens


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


class TranscriptMismatch(RejectedOutput):
    def __init__(self, reason, heard=None):
        super().__init__(reason)
        self.heard = heard


class ASRDisagreement(RejectedOutput):
    pass


def _timed_cues(raw, duration):
    try:
        cues = json.loads(_clean_json(raw))
    except ValueError:
        raise RejectedOutput("Recorded caption response is not valid JSON") from None
    end = 0
    if not isinstance(cues, list) or not cues:
        raise RejectedOutput("Missing recorded speech transcript")
    for cue in cues:
        if not isinstance(cue, dict):
            raise RejectedOutput("Malformed caption cue")
        a, b = cue.get("start"), cue.get("end")
        if not (type(a) in (float, int) and type(b) in (float, int) and end <= a < b <= duration + .03
                and a < duration and round(min(b, duration)-a, 3) >= .12):
            raise RejectedOutput("Unusable recognition timing")
        if not (all(isinstance(cue.get(k), str) and cue[k].strip() for k in ("text", "en"))
                and len(cue["text"].split()) <= 8 and not re.search(r"[\u0b80-\u0bff]", cue["en"])):
            raise RejectedOutput("Invalid phrase length or caption translation")
        cue["end"] = end = min(b, duration)
    return cues


def _aligned_cues(raw, sa):
    cues = _timed_cues(raw, sa.duration_s)
    heard = " ".join(c["text"] for c in cues)
    story = sa.section == "Story"
    if not tokens(heard) or spoken_tokens(sa.sentence, story) != spoken_tokens(heard, story):
        raise TranscriptMismatch("Recorded speech disagrees with approved narration", heard)
    return cues


def _possible_romanization(sa, exc):
    # Decide how to retry recognition, never whether to accept a transcript.
    if not isinstance(exc, TranscriptMismatch) or not exc.heard:
        return False
    def counts(text):
        return len(re.findall(r"[\u0b80-\u0bff]+", text)), len(re.findall(r"[A-Za-z]+", text))
    tamil, latin = counts(sa.sentence)
    heard_tamil, heard_latin = counts(exc.heard)
    return tamil - heard_tamil >= 3 and heard_latin - latin >= 3


def _verify_independent(sa, heard):
    directory = os.getenv("TAMIL_ASR_MODEL_DIR")
    if not directory:
        return
    try:
        other = independent_transcript(directory, sa.audio_path)
    except Exception:
        record("ASR_UNAVAILABLE", segment=sa.scene_idx)
        raise ASRDisagreement("Independent ASR unavailable; review required") from None
    story = sa.section == "Story"
    if not tokens(other) or spoken_tokens(other, story) != spoken_tokens(heard, story):
        record("ASR_DISAGREEMENT", segment=sa.scene_idx, **comparison(heard, other, story=story))
        raise ASRDisagreement("Independent recognition disagrees; review required")


def transcribe_voice(audios, engine=None, cache_dir=None, repair=None):
    engine = engine or GeminiEngine()
    for sa in audios:
        for attempt in range(2):
            sa.spoken_cues = ()
            try:
                _transcribe_one(sa, engine, cache_dir)
            except TranscriptMismatch as exc:
                if exc.heard is not None:
                    record("TRANSCRIPT_MISMATCH", segment=sa.scene_idx, duration=sa.duration_s,
                           attempt=attempt + 1, **comparison(sa.sentence, exc.heard, story=sa.section == "Story"))
                    _verify_independent(sa, exc.heard)
                if sa.speech_cache_path:
                    sa.speech_cache_path.unlink(missing_ok=True)
                campaign.rejected_take(sa.take_inputs, reject=True, pickup=sa.pickup)
                if attempt or not repair or sa.pickup:
                    raise
                repair(sa)
            except BudgetHold:
                raise
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                record("AUDIO_STRUCTURE_FAILURE", segment=sa.scene_idx)
                raise
            except (WaitingForProvider, ValueError) as exc:
                record("ASR_UNAVAILABLE" if isinstance(exc, WaitingForProvider) else "INVALID_ASR_RESPONSE",
                       segment=sa.scene_idx)
                raise
            else:
                _verify_independent(sa, " ".join(c["text"] for c in sa.spoken_cues))
                break


def _transcribe_one(sa, engine, cache_dir):
    # Check the isolated voice stem; background music can hide a missing passage.
    encoded = subprocess.run(["ffmpeg", "-nostdin", "-v", "info", "-nostats", "-i", str(sa.audio_path),
        "-vn", "-af", "silencedetect=noise=-50dB:d=0.3", "-ac", "1", "-ar", "24000", "-f", "mp3", "-"],
        capture_output=True, check=True, timeout=120)
    intervals = [(float(a), float(b)) for a, b in re.findall(
        rb"silence_start: ([0-9.]+).*?silence_end: ([0-9.]+)", encoded.stderr, re.S)]
    silent = any(b-a >= 5 or b-a >= sa.duration_s-.03 for a, b in intervals)
    record("AUDIO_STRUCTURE_FAILURE" if silent else "AUDIO_CHECK", segment=sa.scene_idx,
           script_id=campaign.digest(sa.sentence)[:16], pickup=sa.pickup,
           duration=sa.duration_s, silence=intervals[:30], audio_id=hashlib.sha256(encoded.stdout).hexdigest()[:16])
    if silent:
        raise TranscriptMismatch("Excessive silence in recorded narration")
    audio = encoded.stdout
    key = hashlib.sha256(b"spoken-cues-v1" + audio + sa.sentence.encode()).hexdigest()
    cached = cache_dir / (key + ".json") if cache_dir else None
    if cached and cached.exists():
        try:
            sa.spoken_cues = _aligned_cues(cached.read_text(), sa)
            return
        except (ValueError, KeyError, TypeError):
            pass
    prompt = ("Transcribe the actual speech in this recording, never guess missing words. Write spoken Tamil "
              "including colloquial dialogue and Tamil names in Tamil script throughout the entire clip. "
              "No romanized Tamil or English sound-alikes. Use Latin letters only for actual English terms "
              "in text. Separate names from titles and kinship words. Preserve quoted dialogue, "
              "case endings, negations and changes of speaker. Return JSON array of short phrases "
              "(1-6 words each), each with start and end in decimal seconds relative to this clip, text "
              "verbatim, and en (faithful English translation preserving names, numbers and negation). "
              "Group short words into readable phrases, not flashes. Exclude silence; do not paraphrase the transcript.")
    schema = {"type": "ARRAY", "items": {"type": "OBJECT", "required": ["start", "end", "text", "en"],
              "properties": {k: {"type": "NUMBER" if k in ("start", "end") else "STRING"}
                             for k in ("start", "end", "text", "en")}}}
    def recognize(data, mime, duration, validate):
        return _generate_with_retry(engine.client, engine.model_name,
            [f"{prompt} The clip lasts {duration:.3f} seconds. Timestamps must not overlap or extend past its end.",
             types.Part.from_bytes(data=data, mime_type=mime)],
            fallback_models=engine.fallback_models, route_kind="spoken_captions",
            validate_response=validate, response_schema=schema)
    try:
        raw = recognize(audio, "audio/mpeg", sa.duration_s, lambda raw: _aligned_cues(raw, sa))
        sa.spoken_cues = _aligned_cues(raw, sa)
    except RejectedOutput as exc:
        romanized = _possible_romanization(sa, exc)
        if romanized:
            record("RETRY_TAMIL_SCRIPT", segment=sa.scene_idx)
            prompt += (" Listen again from scratch. The previous transcription switched scripts. "
                       "Check every text field for Tamil written in Latin letters before returning JSON.")
        with open(sa.audio_path, "rb") as recording:
            clip = AudioSegment.from_file(recording).set_channels(1).set_frame_rate(24000)
        cuts = [0]
        # Keep language context for a script retry. Otherwise split only at real pauses.
        if not romanized:
            pauses = [(a+b)//2 for a, b in detect_silence(clip, min_silence_len=220, silence_thresh=-38, seek_step=10)]
            targets = range(16000, len(clip)-4000, 16000)
            # A fixed 16s cut can miss the only natural pause in a 21s chapter.
            if sa.section == "Story" and len(targets) == 1:
                targets = [len(clip)//2]
            for target in targets:
                candidates = [p for p in pauses if abs(p-target) <= 5000 and cuts[-1]+4000 <= p <= len(clip)-4000]
                if candidates:
                    cuts.append(min(candidates, key=lambda p: abs(p-target)))
            if len(cuts) < 2 or len(cuts) > 8:
                raise
            record("RETRY_AT_PAUSES", segment=sa.scene_idx, cuts_ms=cuts[1:])
        merged = []
        for a, b in zip(cuts, [*cuts[1:], len(clip)]):
            duration = (b-a)/1000
            with clip[a:b].export(format="wav") as wav:
                raw = recognize(wav.read(), "audio/wav", duration, lambda text: _timed_cues(text, duration))
            merged.extend({**cue, "start": round(a/1000 + cue["start"], 6),
                           "end": round(a/1000 + cue["end"], 6)} for cue in _timed_cues(raw, duration))
        sa.spoken_cues = _aligned_cues(json.dumps(merged), sa)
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
    # Keep only painted pixels in memory, not one 1080x1920 RGB + float mask per pause.
    clips, at = [], 0.
    for text, duration in caption_pages(sa):
        if text:
            overlay = draw_overlay(replace(sa, sentence=text))
            bounds = overlay.getbbox()
            if not bounds:
                raise ValueError("Empty overlay for spoken caption")
            page = ImageClip(np.array(overlay.crop(bounds)), transparent=True)
            clips.append(page.set_position(bounds[:2]).set_start(at).set_duration(duration))
        at += duration
    if not clips:
        raise ValueError("No readable speech captions")
    return CompositeVideoClip(clips, size=overlay.size).set_duration(at)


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
