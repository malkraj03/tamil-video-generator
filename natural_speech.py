"""Expressive Gemini speech with delivery metadata kept outside the transcript."""

import base64
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, replace
from io import BytesIO
from pathlib import Path

import studio_ai
if not studio_ai.active():
    from google import genai
import campaign
import free_tier
from pydub import AudioSegment
from pydub.exceptions import CouldntDecodeError

from config import GEMINI_API_KEY
from model_routing import RouteWindow
from resilience import Manager, WaitingForProvider
from production_budget import BudgetHold
from release_diagnostics import record
from tamil_delivery import DEMONSTRATOR, direction, intent


@dataclass(frozen=True)
class NarrationProfile:
    name: str
    voice: str
    purpose: str


_WARM_FACTS = NarrationProfile("warm_facts", "Sulafat", "facts")
_EXPLANATORY_FACTS = NarrationProfile("explanatory_facts", "Charon", "facts")
_EMOTIONAL_STORY = NarrationProfile("emotional_story", "Sulafat", "story")

_EXPLANATORY_CATEGORIES = {
    "construction", "agriculture", "everyday products", "vehicles", "engineering",
    "tamil history", "indian history", "world history", "science facts",
    "technology & ai", "space & astronomy", "engineering marvels",
    "mysteries & unsolved cases",
    "everyday science and technology", "surprising historical incidents", "space and ai",
    "inventions and their origins", "tamil nadu history and discoveries",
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


def staging_voice(purpose):
    """Prefer a male narrator for the unpublished pilot and standalone Shorts."""
    key = "INSTAGRAM_GEMINI_TTS_VOICE" if purpose == "story" else "GEMINI_TTS_VOICE"
    override = os.getenv(key, "auto").strip()
    return select_narration_profile(purpose, voice_override=(
        "Charon" if override.lower() in ("", "auto") else override)).voice


def delivery_style(section: str, purpose: str, text: str = "", *, pickup=False) -> str:
    language = "" if purpose == "story" else "Colloquial Indian Tamil and natural Indian English code-switching. "
    base = (
        "A warm, relaxed Tamil storyteller speaking personally to one listener. "
        f"{language}"
        "Keep one consistent voice and accent across both languages. "
        "Connected conversational phrasing with subtle emphasis, varied intonation "
        "and short natural breaths. Comfortable speaking pace, not rushed or drawn out. "
        "No announcer cadence, sales pitch, theatrical crying, forced laughter or shouting. "
        "Read only the exact transcript; do not add, translate or repeat words. "
    )
    if purpose == "story":
        base += (
            "Tell an intimate fictional story with understated emotion. "
            "Keep the speaker's everyday Tamil register as scripted. Carry the thought through "
            "short sentences in one breath. React as if the other person is beside you. "
            "Let familiar words flow together, but keep every word and ending audible. "
            "Change language only where the text does. "
            "Let the meaning and dialogue guide the feeling. Tenderness should be gentle, "
            "surprise a small shift in emphasis; avoid performing every line as a climax. "
            "When a familiar detail returns, let its new meaning change the emphasis. "
            "Give the listener a short breath before the reveal, then say it plainly. "
            "Keep quiet lines clear; no spooky whisper or imitation of another narrator. "
        )
    elif purpose == "short" and section == "Story":
        base += ("Play this fictional exchange straight. Use a small shift of emphasis on the unexpected "
                 "word. Leave room for the other speaker; no ominous whisper or canned laugh. ")
    else:
        base += DEMONSTRATOR + ("Stress the part that changes, then relax "
                 "on the explanation. Carry the same thought through camera cuts. No rhythmic "
                 "pause after each noun, repeated question tunes or artificial excitement. ")
    base += direction(intent(text, section)) + " "
    if section.lower() == "hook":
        base += "Open with genuine curiosity and a small upward inflection on the question. "
        if purpose == "short":
            base += "Start immediately; deliver this short phrase naturally in 1-2 seconds without trailing silence. "
    elif section.lower() == "conclusion":
        base += "Land the payoff with quiet satisfaction and a relaxed, complete ending. "
    elif section.lower() == "deep dive":
        base += "Explain the detail clearly without switching to a formal lecture voice. "
    if pickup and purpose == "story":
        base += (
            "Retake: read the printed Tamil as written, even inside dialogue. "
            "Keep each word distinct, including short connecting words. "
            "Keep the rhythm of a conversation rather than separating each word. "
            "Convey emotion through pitch and pauses, not by changing the wording. "
        )
    elif pickup:
        base += "Retake: articulate each name and technical term clearly; preserve every spoken word and natural phrasing. "
    guide = {"UNESCO": "you-NESS-koh", "LUFS": "luffs", "AI": "A I",
             "Thanjavur": "தஞ்சாவூர்", "Brihadisvara": "பிரகதீஸ்வரர்"}
    hints = [f"{term}: {pron}" for term, pron in guide.items() if re.search(
        r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])", text, re.I)]
    if purpose == "story":
        if "தனியாக" in text.split():
            hints.append("தனியாக: voice the final க syllable gently before the next word")
        if "இந்தக் கயிறை" in text:
            hints.append("இந்தக் கயிறை: sustain the doubled k across the word boundary; "
                         "articulate the ற in கயிறை clearly")
        if "இழுத்தால்" in text:
            hints.append("இழுத்தால்: finish the long vowel with an audible final ல் before continuing")
        if "ஒரு கோடு" in text:
            hints.append("கோடு: sustain the long ஓ vowel in the first syllable")
    return base + (" Pronunciation only, never read these instructions: " + "; ".join(hints) if hints else "")


class GeminiNarrator:
    _last_request_started = 0.0

    def __init__(self, model: str, voice: str, cache_dir: Path, purpose="facts"):
        if studio_ai.active():
            self.primary_model = self.model = studio_ai.policy()["speech"][0]
            self.voice, self.cache_dir, self.purpose = voice, cache_dir, purpose
            cache_dir.mkdir(parents=True, exist_ok=True)
            return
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

    def synthesize(self, text: str, output: Path, section: str, *, pickup=False, mood=None):
        if studio_ai.active():
            style = delivery_style(section, self.purpose, text, pickup=pickup)
            policy = studio_ai.policy()
            speaker = policy["voices"][self.voice]
            mood = mood or intent(text, section)
            explainer = self.purpose != "story" and section != "Story"
            cached = self._cache_path([self.model, policy["limits"][self.model]["digest"], "pcm-v4"], [speaker, style, mood, pickup], text)
            if not cached.is_file():
                encoded = studio_ai.invoke("speech", dict(text=text, speaker=speaker, style=style,
                                                          pickup=pickup, mood=mood, explainer=explainer))
                raw = base64.b64decode(encoded, validate=True)
                self._validate(raw, text)
                tmp = cached.with_suffix(".tmp")
                tmp.write_bytes(raw)
                tmp.replace(cached)
            raw = cached.read_bytes()
            self._validate(raw, text)
            output.write_bytes(raw)
            return cached
        fallback = os.getenv("GEMINI_TTS_FALLBACK_MODEL", "").strip()
        cloud = ("cloud:" + os.getenv("CLOUD_TTS_MODEL", "gemini-2.5-flash-tts")
                 if not free_tier.enabled() and os.getenv("ENABLE_CLOUD_TTS_BACKUP") == "true" else "")
        window = RouteWindow("speech", [self.primary_model] if free_tier.enabled() else [self.primary_model, fallback, cloud])
        if not window.days and self.model in window.routes:
            window.routes.remove(self.model)
            window.routes.insert(0, self.model)
        style = delivery_style(section, self.purpose, text, pickup=pickup)
        # Staged story takes are restored only by campaign.stage, after checking the
        # revision, artifact and audio digest. A shared WAV cache proves none of these.
        reusable = [] if campaign.active() and self.purpose == "story" else window.routes
        for model in reusable:
            cached = self._cache_path(model, style, text)
            if cached.is_file():
                try:
                    raw = cached.read_bytes()
                    self._validate(raw, text)
                except (ValueError, OSError):
                    cached.unlink(missing_ok=True)
                    continue
                output.write_bytes(raw)
                return cached
        def speak(model):
            self.model = model
            return self._synthesize(text, output, style)
        try:
            # A provider outage must not spend all three vertical voice calls
            # on the first chapter. A verified pronunciation pickup is separate.
            staged = campaign.active() and free_tier.enabled() and self.purpose in ("story", "short")
            Manager().run("speech", window.routes, self.primary_model, speak, attempts=1 if staged else 3,
                          prefer=window.success,
                          health=None if free_tier.enabled() else lambda m: self.client.models.get(model=m) if not m.startswith("cloud:") else None)
            return self._cache_path(self.model, style, text)
        except BudgetHold:
            record("QUOTA_HOLD")
            raise
        except WaitingForProvider as exc:
            record("TTS_PROVIDER_FAILURE")
            if free_tier.enabled():
                raise
            raise SpeechUnavailable(f"{exc}. No automatic downgrade to Edge voice.") from None
        except ValueError:
            record("TTS_PROVIDER_FAILURE")
            raise

    def _cache_path(self, model, style, text):
        key = hashlib.sha256(json.dumps(
            [model, self.voice, style, text], ensure_ascii=False
        ).encode()).hexdigest()
        return self.cache_dir / f"{key}.wav"

    def _synthesize(self, text: str, output: Path, style: str):
        cached = self._cache_path(self.model, style, text)
        free_tier.reserve(self.model, len((text + style).encode()) + 64)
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
        remaining = 0 if free_tier.enabled() else 12.0 - (time.monotonic() - GeminiNarrator._last_request_started)
        if remaining > 0:
            time.sleep(remaining)
        GeminiNarrator._last_request_started = time.monotonic()
        response = self.client.interactions.create(
            timeout=120.0, model=self.model,
            input=[{"type": "user_input", "content": [{"type": "text", "text": text,
                    "annotations": [{"type": "speech_metadata", "style": style}]}]}],
            response_format={"type": "audio"}, generation_config={"speech_config": [{"voice": self.voice}]})
        block = response.output_audio
        if block is None or not block.data:
            raise ValueError("Speech provider returned no audio")
        raw = base64.b64decode(block.data, validate=True)
        self._validate(raw, text)
        temporary = cached.with_suffix(".part")
        temporary.write_bytes(raw)
        temporary.replace(cached)
        output.write_bytes(raw)

    @staticmethod
    def _validate(raw: bytes, text: str):
        if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
            record("AUDIO_STRUCTURE_FAILURE")
            raise ValueError("Expected WAV speech output")
        try:
            audio = AudioSegment.from_file(BytesIO(raw), format="wav")
        except CouldntDecodeError as exc:
            record("AUDIO_STRUCTURE_FAILURE")
            raise ValueError("Undecodable WAV speech output") from exc
        duration = len(audio) / 1000
        # Catch empty output and pathological repetitions; this is not ASR.
        if not audio.rms or duration < .3 or duration > max(30, len(text.split()) * 3):
            record("AUDIO_STRUCTURE_FAILURE", duration=duration)
            raise ValueError("Empty or implausible speech output")


class SpeechUnavailable(RuntimeError):
    """A transient speech failure eligible for same-voice model failover."""
