"""Expressive Gemini speech with delivery metadata kept outside the transcript."""

import base64
import hashlib
import json
import logging
import os
import re
import time
from dataclasses import dataclass, replace
from io import BytesIO
from pathlib import Path

from google import genai
from pydub import AudioSegment

from config import GEMINI_API_KEY
from model_routing import RouteWindow


@dataclass(frozen=True)
class NarrationProfile:
    name: str
    voice: str
    purpose: str


_WARM_FACTS = NarrationProfile("warm_facts", "Sulafat", "facts")
_EXPLANATORY_FACTS = NarrationProfile("explanatory_facts", "Charon", "facts")
_EMOTIONAL_STORY = NarrationProfile("emotional_story", "Sulafat", "story")

_EXPLANATORY_CATEGORIES = {
    "tamil history", "indian history", "world history", "science facts",
    "technology & ai", "space & astronomy", "engineering marvels",
    "mysteries & unsolved cases",
}
_WARM_CATEGORIES = {
    "psychology", "trending topics", "unknown & surprising facts", "fun facts",
}
_EXPLANATORY_TOPIC = re.compile(
    r"\b(history|ancient|archaeology|engineering|physics|astronomy|technology|"
    r"civilization|empire|science|space|ai)\b", re.IGNORECASE,
)


def select_narration_profile(purpose="facts", category="", topic="", voice_override=None):
    """Choose once per video using editorial context, without another API call.

    These are the two voices and three delivery profiles approved in the auditions.
    Story casting stays stable across episodes. A voice override changes casting
    only, preserving the facts/story delivery instructions.
    """
    category = (category or "").strip().casefold()
    if purpose == "story":
        profile = _EMOTIONAL_STORY
    elif category in _EXPLANATORY_CATEGORIES:
        profile = _EXPLANATORY_FACTS
    elif category in _WARM_CATEGORIES:
        profile = _WARM_FACTS
    elif _EXPLANATORY_TOPIC.search(topic or ""):
        profile = _EXPLANATORY_FACTS
    else:
        profile = _WARM_FACTS

    override = (voice_override or "auto").strip().casefold()
    if override and override != "auto":
        approved_voices = {"sulafat": "Sulafat", "charon": "Charon"}
        if override not in approved_voices:
            raise ValueError("Expressive voice must be auto, Sulafat, or Charon")
        profile = replace(profile, voice=approved_voices[override])
    return profile


def delivery_style(section: str, purpose: str) -> str:
    base = (
        "A warm, relaxed Tamil storyteller speaking personally to one listener. "
        "Colloquial Indian Tamil and natural Indian English code-switching. "
        "Keep one consistent voice and accent across both languages. "
        "Connected conversational phrasing with subtle emphasis, varied intonation "
        "and short natural breaths. Comfortable speaking pace, not rushed or drawn out. "
        "No announcer cadence, sales pitch, theatrical crying, forced laughter or shouting. "
        "Read only the exact transcript; do not add, translate or repeat words. "
    )
    if purpose == "story":
        base += (
            "Tell an intimate fictional story with understated emotion. "
            "Let the meaning and dialogue guide the feeling. Tenderness should be gentle, "
            "surprise a small shift in emphasis; avoid performing every line as a climax. "
            "When a familiar detail returns, let its new meaning change the emphasis. "
            "Give the listener a short breath before the reveal, then say it plainly. "
            "Keep quiet lines clear; no spooky whisper or imitation of another narrator. "
        )
    else:
        base += "Sound curious and lightly playful while explaining an interesting fact to a friend. "
    if section.lower() == "hook":
        base += "Open with genuine curiosity and a small upward inflection on the question. "
    elif section.lower() == "conclusion":
        base += "Land the payoff with quiet satisfaction and a relaxed, complete ending. "
    elif section.lower() == "deep dive":
        base += "Explain the detail clearly without switching to a formal lecture voice. "
    return base


class GeminiNarrator:
    _last_request_started = 0.0

    def __init__(self, model: str, voice: str, cache_dir: Path, purpose="facts"):
        if not GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY is required for expressive narration")
        self.primary_model = model
        self.model, self.voice, self.purpose = model, voice, purpose
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.client = genai.Client(
            api_key=GEMINI_API_KEY,
            http_options={"api_version": "v1beta", "timeout": 120000,
                          "retry_options": {"attempts": 1}},
        )

    def synthesize(self, text: str, output: Path, section: str):
        fallback = os.getenv("GEMINI_TTS_FALLBACK_MODEL", "").strip()
        cloud = ("cloud:" + os.getenv("CLOUD_TTS_MODEL", "gemini-2.5-flash-tts")
                 if os.getenv("ENABLE_CLOUD_TTS_BACKUP") == "true" else "")
        window = RouteWindow("speech", [self.primary_model, fallback, cloud])
        if not window.days and self.model in window.routes:
            window.routes.remove(self.model)
            window.routes.insert(0, self.model)
        style = delivery_style(section, self.purpose)
        for model in window.routes:
            cached = self._cache_path(model, style, text)
            if cached.is_file():
                try:
                    raw = cached.read_bytes()
                    self._validate(raw, text)
                except (ValueError, OSError):
                    cached.unlink(missing_ok=True)
                    continue
                output.write_bytes(raw)
                return
        for index, model in enumerate(window.routes):
            self.model = model
            try:
                self._synthesize(text, output, section)
            except SpeechUnavailable:
                if index + 1 == len(window.routes):
                    raise
                logging.getLogger(__name__).warning("%s unavailable; trying %s with %s voice",
                                                     model, window.routes[index + 1], self.voice)
                continue
            window.success(model)
            return

    def _cache_path(self, model, style, text):
        key = hashlib.sha256(json.dumps(
            [model, self.voice, style, text], ensure_ascii=False
        ).encode()).hexdigest()
        return self.cache_dir / f"{key}.wav"

    def _synthesize(self, text: str, output: Path, section: str):
        style = delivery_style(section, self.purpose)
        cached = self._cache_path(self.model, style, text)
        if self.model.startswith("cloud:"):
            from cloud_speech import synthesize_wav, CloudRouteUnavailable
            try:
                raw = synthesize_wav(text, style, self.voice, self.model.removeprefix("cloud:"))
                self._validate(raw, text)
            except (CloudRouteUnavailable, ValueError) as exc:
                raise SpeechUnavailable(f"Cloud speech route unavailable: {type(exc).__name__}") from None
            temporary = cached.with_suffix(".part")
            temporary.write_bytes(raw)
            temporary.replace(cached)
            output.write_bytes(raw)
            return
        for attempt in range(3):
            try:
                # Pace requests rather than bursting into the provider's minute quota.
                remaining = 12.0 - (time.monotonic() - GeminiNarrator._last_request_started)
                if remaining > 0:
                    time.sleep(remaining)
                GeminiNarrator._last_request_started = time.monotonic()
                response = self.client.interactions.create(
                    timeout=120.0,
                    model=self.model,
                    input=[{"type": "user_input", "content": [{
                        "type": "text", "text": text,
                        "annotations": [{"type": "speech_metadata", "style": style}],
                    }]}],
                    response_format={"type": "audio"},
                    generation_config={"speech_config": [{"voice": self.voice}]},
                )
                block = response.output_audio
                if block is None or not block.data:
                    raise ValueError("Speech provider returned no audio")
                raw = base64.b64decode(block.data, validate=True)
                self._validate(raw, text)
                temporary = cached.with_suffix(".part")
                temporary.write_bytes(raw)
                temporary.replace(cached)
                output.write_bytes(raw)
                return
            except Exception as exc:
                code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
                transient = code in {429, 500, 502, 503, 504}
                fallback = os.getenv("GEMINI_TTS_FALLBACK_MODEL", "").strip()
                if transient and attempt < 2 and not (code == 429 and fallback and fallback != self.model):
                    # A bounded cooldown; never inherit an hours-long Retry-After.
                    time.sleep(30 if code == 429 else 2 ** (attempt + 1))
                    continue
                # Do not log exceptions containing full requests or credentials.
                raise (SpeechUnavailable if transient else RuntimeError)(
                    f"Expressive narration failed ({type(exc).__name__}, status={code}). "
                    "Retry after provider recovery. No automatic downgrade to Edge voice."
                ) from None

    @staticmethod
    def _validate(raw: bytes, text: str):
        if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
            raise ValueError("Expected WAV speech output")
        audio = AudioSegment.from_file(BytesIO(raw), format="wav")
        duration = len(audio) / 1000
        # Catch empty output and pathological repetitions; this is not ASR.
        if not audio.rms or duration < .3 or duration > max(30, len(text.split()) * 3):
            raise ValueError("Empty or implausible speech output")


class SpeechUnavailable(RuntimeError):
    """A transient speech failure eligible for same-voice model failover."""
