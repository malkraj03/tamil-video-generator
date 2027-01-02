"""
TTS Engine - Generate Tamil speech from screenplay scenes using edge-tts.

Produces one audio file per sentence so that timing data is available
for subtitle synchronisation and per-sentence image display.

Returns a list of SentenceAudio dicts:
  {
    "sentence": str,
    "audio_path": Path,
    "duration_s": float,
    "scene_idx": int,
    "section": str,
  }
"""

import asyncio
import copy
import logging
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import campaign
import edge_tts
import studio_ai
from pydub import AudioSegment
from pydub.effects import compress_dynamic_range, high_pass_filter, low_pass_filter
from pydub.silence import detect_leading_silence, detect_silence

from config import AUDIO_DIR, TEMP_DIR, TTS_VOICE, TTS_DEFAULT_RATE, TTS_HOOK_RATE
from release_diagnostics import record
from tamil_delivery import scene_intent

logger = logging.getLogger(__name__)


class HookTimingError(ValueError):
    def __init__(self, seconds):
        self.seconds = seconds
        super().__init__(f"Short hook measured {seconds:.2f}s; expected 1-2s")


def _fit_hook(path, seconds):
    """Correct small timing misses without clipping words, changing pitch or editing the cache."""
    if 1 <= seconds <= 2:
        return seconds
    tempo = seconds / (1.04 if seconds < 1 else 1.96)
    if not 0.92 <= tempo <= 1.08:
        raise HookTimingError(seconds)
    candidate = path.with_suffix(".paced.wav")
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(path),
                        "-af", f"atempo={tempo:.6f}", str(candidate)], check=True, timeout=15)
        with candidate.open("rb") as stream:
            measured = len(AudioSegment.from_wav(stream)) / 1000
        if not 1 <= measured <= 2:
            raise HookTimingError(seconds)
        candidate.replace(path)
        return measured
    except (subprocess.SubprocessError, OSError) as exc:
        raise HookTimingError(seconds) from exc
    finally:
        candidate.unlink(missing_ok=True)

# Friendly-name -> edge-tts voice mapping (so .env can use either form)
_VOICE_ALIASES = {
    "male_in": "ta-IN-ValluvarNeural",
    "female_in": "ta-IN-PallaviNeural",
    "male_lk": "ta-LK-KumarNeural",
    "female_lk": "ta-LK-SaranyaNeural",
    "male_my": "ta-MY-SuryaNeural",
    "female_my": "ta-MY-KaniNeural",
    "male_sg": "ta-SG-VenbaNeural",
    "female_sg": "ta-SG-AnbuNeural",
}


def _resolve_voice(voice: str) -> str:
    return _VOICE_ALIASES.get(voice, voice)

_SECTION_RATES = {
    "Hook": TTS_HOOK_RATE,
    "Introduction": "+0%",
    "Background": "-1%",
    "Main Content Part 1": "+0%",
    "Main Content Part 2": "-1%",
    "Deep Dive": "-2%",
    "Conclusion": "-1%",
}

_SENTENCE_GAP_MS = 500
_SCENE_GAP_MS = 900


def _section_rate(section: str, sentence: str) -> str:
    rate = _SECTION_RATES.get(section, TTS_DEFAULT_RATE)
    sentence = (sentence or "").strip()
    if section == "Hook" and sentence.endswith(("?", "!", ". . .", "...", "…")):
        return "+2%"
    if len(sentence.split()) > 22 and section in {"Deep Dive", "Background"}:
        return "-2%"
    return rate


def _sentence_gap_ms(sentence: str, section: str) -> int:
    gap = 420 if section == "Hook" else _SENTENCE_GAP_MS
    text = (sentence or "").strip()
    if text.endswith(("?", "!", "...", "…")):
        gap += 180
    elif text.endswith((",", ";", ":")):
        gap += 80
    if len(text.split()) <= 5:
        gap = max(280, gap - 120)
    return gap


def _scene_gap_ms(section: str) -> int:
    if section == "Hook":
        return 700
    if section in {"Deep Dive", "Conclusion"}:
        return 1050
    return _SCENE_GAP_MS


def _join_sentence(left, right):
    # A midpoint cut keeps only half the original pause. A dry retake
    # may have no padding at all. Retain a detectable pause without trimming speech.
    trailing = detect_leading_silence(left[-220:].reverse(), silence_threshold=-38, chunk_size=1)
    leading = detect_leading_silence(right[:220], silence_threshold=-38, chunk_size=1)
    missing = 220 - trailing - leading
    if missing > 0:
        left += AudioSegment.silent(duration=missing, frame_rate=left.frame_rate)
    return left + right


def _master_voice(seg: AudioSegment) -> AudioSegment:
    seg = seg.set_channels(1)
    seg = high_pass_filter(seg, 65)
    seg = low_pass_filter(seg, 11000)
    seg = compress_dynamic_range(seg, threshold=-20.0, ratio=1.5, attack=15, release=180)
    # Bound the gain by BOTH average level and peak headroom.
    if seg.rms:
        seg = seg.apply_gain(min(-19 - seg.dBFS, -3 - seg.max_dBFS))
    return seg.fade_in(25).fade_out(60)


@dataclass
class SentenceAudio:
    sentence: str
    audio_path: Path
    duration_s: float
    scene_idx: int
    section: str
    subtitle: str = ""
    gap_after_s: float = 0.3
    natural_delivery: bool = False
    shot_weights: tuple = ()
    spoken_cues: tuple = ()
    reply: bool = False
    speech_cache_path: Path | None = None
    take_inputs: tuple = ()
    pickup: bool = False
    story_pickup: tuple = ()
    delivery_mood: str = ""

    @property
    def clip_duration_s(self) -> float:
        return self.duration_s + self.gap_after_s

    @property
    def visual_shots(self):
        """Distribute continuous narration over its original illustrative shots."""
        if not self.shot_weights:
            return [(self.scene_idx, self.clip_duration_s)]
        total = sum(weight for _, weight in self.shot_weights)
        return [(idx, self.duration_s * weight / total +
                 (self.gap_after_s if i == len(self.shot_weights) - 1 else 0))
                for i, (idx, weight) in enumerate(self.shot_weights)]


def set_audio_timeline(audios: List[SentenceAudio]) -> None:
    """One shared timeline for narration, picture and subtitles."""
    for i, sa in enumerate(audios):
        if i == len(audios) - 1:
            sa.gap_after_s = 0.0
        elif sa.natural_delivery:
            # The expressive engine already performs the pauses inside each utterance.
            sa.gap_after_s = .35 if audios[i + 1].section != sa.section else .18
            if sa.delivery_mood:
                following = audios[i + 1]
                if (sa.section == following.section and sa.section != "Story"
                        and sa.delivery_mood in ("notice", "connect", "explain")
                        and not sa.reply and not following.reply):
                    sa.gap_after_s = .08 if sa.sentence.rstrip().endswith((",", ":", ";")) else .14
                elif sa.reply != following.reply and sa.section == following.section:
                    # A real answer comes sooner than the pause for a viewer to guess.
                    sa.gap_after_s = {"tender": .48, "suspense": .38,
                                      "wry": .28}.get(following.delivery_mood, .16)
                else:
                    sa.gap_after_s = max(sa.gap_after_s, {"invite": .48, "discover": .28,
                                         "resolve": .46, "explain": .26, "suspense": .48,
                                         "tender": .54}.get(sa.delivery_mood, .18))
        elif audios[i + 1].section != sa.section:
            sa.gap_after_s = _scene_gap_ms(sa.section) / 1000
        else:
            sa.gap_after_s = _sentence_gap_ms(sa.sentence, sa.section) / 1000


class TTSEngine:
    """Generate Tamil narration audio from screenplay scenes."""

    def __init__(self, voice: str = TTS_VOICE, output_dir: Path = AUDIO_DIR,
                 provider: str = None, purpose: str = "facts",
                 expressive_voice: str = None, category: str = "", topic: str = ""):
        self.voice = _resolve_voice(voice)
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)
        local = os.getenv("STUDIO_MODE") == "local"
        self.provider = "local" if local else provider or os.getenv("TTS_PROVIDER", "gemini")
        if not local and self.provider not in {"gemini", "edge"}:
            raise ValueError("TTS_PROVIDER must be gemini or edge")
        self._narrator = None
        self.narration_profile = None
        if self.provider in ("gemini", "local"):
            from natural_speech import GeminiNarrator, select_narration_profile
            self.narration_profile = select_narration_profile(
                purpose=purpose, category=category, topic=topic,
                voice_override=(expressive_voice if expressive_voice is not None
                                else os.getenv("GEMINI_TTS_VOICE", "auto")),
            )
            self._narrator = GeminiNarrator(
                model=os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts"),
                voice=self.narration_profile.voice,
                cache_dir=(TEMP_DIR / "cycle-work" / "speech" if os.getenv("DOCUMENTARY_TRANCHE") == "true"
                           else self.output_dir / "speech_cache"),
                purpose="short" if purpose == "short" else self.narration_profile.purpose,
            )
            logger.info("Narration profile: %s (%s, %s delivery)",
                        self.narration_profile.name, self.narration_profile.voice,
                        self.narration_profile.purpose)

    # ── async core ───────────────────────────────────────────

    async def _synthesize(self, text: str, path: str, rate: str):
        comm = edge_tts.Communicate(text, self.voice, rate=rate)
        await comm.save(path)

    def _tts(self, text: str, path: str, rate: str = TTS_DEFAULT_RATE):
        asyncio.run(self._synthesize(text, path, rate))

    # ── public API ───────────────────────────────────────────

    def generate_scene_audio(
        self, scenes: List[Dict], run_id: str
    ) -> List[SentenceAudio]:
        """
        Generate per-sentence audio for every scene.

        Args:
            scenes: list of screenplay scenes (from screenplay_engine).
            run_id: unique run identifier for file naming.

        Returns:
            list of SentenceAudio objects with timing data.
        """
        results: List[SentenceAudio] = []
        total_sentences = sum(len(sc.get("sentences", [])) for sc in scenes)
        done = 0
        if self._narrator:
            return self._generate_natural_audio(scenes, run_id)

        for sc_idx, scene in enumerate(scenes):
            section = scene.get("section", "")

            utterances = scene.get("sentences", [])
            if self._narrator:
                # Preserve a connected thought instead of resetting prosody every sentence.
                utterances = self._connected_utterances(utterances)
            for sent_idx, sentence in enumerate(utterances):
                if not sentence or len(sentence.strip()) < 3:
                    continue

                extension = "wav" if self._narrator else "mp3"
                fname = f"{run_id}_s{sc_idx:02d}_{sent_idx:03d}.{extension}"
                fpath = self.output_dir / fname

                try:
                    rate = _section_rate(section, sentence)
                    for attempt in range(1 if self._narrator else 3):
                        try:
                            if self._narrator:
                                self._narrator.synthesize(sentence, fpath, section)
                            else:
                                self._tts(sentence, str(fpath), rate=rate)
                            if self._duration(fpath) <= 0:
                                raise RuntimeError("TTS returned empty audio")
                            break
                        except Exception:
                            if self._narrator or attempt == 2:
                                raise
                            time.sleep(2 ** attempt)
                    dur = self._duration(fpath)
                    results.append(SentenceAudio(
                        sentence=sentence,
                        audio_path=fpath,
                        duration_s=dur,
                        scene_idx=sc_idx,
                        section=section,
                        natural_delivery=bool(self._narrator),
                    ))
                    done += 1
                    if done % 10 == 0:
                        logger.info(f"TTS progress: {done}/{total_sentences}")
                except Exception as e:
                    raise RuntimeError(f"Narration incomplete at scene {sc_idx}, sentence {sent_idx}") from e

        logger.info(f"TTS complete: {len(results)} utterances from {total_sentences} sentences ({self.provider})")
        set_audio_timeline(results)
        return results

    def _generate_natural_audio(self, scenes, run_id):
        """Narrate connected chapters instead of spending one request per shot."""
        groups, current, count = [], [], 0
        # Keep local Parler takes short enough to avoid clipping chapter endings.
        group_limit = 30 if os.getenv("STUDIO_MODE") == "local" else 220
        for idx, scene in enumerate(scenes):
            text = " ".join(s.strip() for s in scene.get("sentences", []) if s.strip())
            if not text:
                continue
            section = scene.get("section", "")
            words = len(text.split())
            new_section = (current and section != current[-1][1]
                           and self._narrator.purpose != "story")
            change_voice = current and bool(scene.get("reply")) != bool(scenes[current[-1][0]].get("reply"))
            change_beat = False
            if current and studio_ai.active():
                previous = scene_intent(scenes[current[-1][0]], current[-1][2])
                following = scene_intent(scene, text)
                # Pointing to a part and explaining it is one thought, not two voice resets.
                continuous = (self._narrator.purpose != "story" and section not in ("Story", "Hook")
                              and {previous, following} <= {"notice", "connect", "explain"})
                change_beat = previous != following and not continuous
            if current and (new_section or change_voice or change_beat or count + words > group_limit):
                groups.append(current)
                current, count = [], 0
            current.append((idx, section, text, words))
            count += words
        if current:
            groups.append(current)

        # Keep one of the three reserved story calls for a pickup. Split long monologues
        # only at a scene boundary, without changing dialogue/actor groupings.
        if self._narrator.purpose == "story" and len(groups) == 1 and count > 90 and len(current) > 1:
            cut = min(range(1, len(current)), key=lambda i: abs(sum(row[3] for row in current[:i]) - count / 2))
            groups = [current[:cut], current[cut:]]

        results = []
        logger.info("Narrating %s visual shots in %s connected speech requests", len(scenes), len(groups))
        for group in groups:
            text = " ".join(row[2] for row in group)
            section = "Story" if self._narrator.purpose == "story" else group[0][1]
            path = self.output_dir / f"{run_id}_s{group[0][0]:02d}_chapter.wav"
            reply = bool(scenes[group[0][0]].get("reply"))
            actor = self._speaker(reply)
            local = studio_ai.active() and bool(os.getenv("STUDIO_STAGE_DIR"))
            mood = scene_intent(scenes[group[0][0]], group[0][2]) if studio_ai.active() else ""
            take = (text, section, actor.voice, actor.purpose) if campaign.active() or local else ()
            if local:
                take += (mood,)
            pickup = studio_ai.rejected_take(take) if local else campaign.rejected_take(take)
            if campaign.active():
                def narrate():
                    if pickup and section == "Story":
                        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
                            source = Path(folder) / "source.wav"
                            plan = campaign.restore_splice_source(take, source)
                            if plan:
                                track = SentenceAudio(text, source, 0, group[0][0], section,
                                                      reply=reply, story_pickup=plan)
                                cache = self._retake(track, actor)
                                source.replace(path)
                                return cache.name
                    cache = actor.synthesize(text, path, section, pickup=pickup)
                    return cache.name
                name = campaign.stage("pickup" if pickup else "narration", take,
                                      narrate, lambda _: [path], model=actor.primary_model)
                speech_cache = actor.cache_dir / name
            elif mood:
                speech_cache = actor.synthesize(text, path, section, pickup=pickup, mood=mood)
            elif pickup:
                speech_cache = actor.synthesize(text, path, section, pickup=True)
            else:
                speech_cache = actor.synthesize(text, path, section)
            duration = self._duration(path)
            if duration <= 0:
                raise RuntimeError("Expressive narration returned empty audio")
            if self._narrator.purpose == "short" and section == "Hook":
                duration = _fit_hook(path, duration)
            results.append(SentenceAudio(
                sentence=text, audio_path=path, duration_s=duration,
                scene_idx=group[0][0], section=section, natural_delivery=True, reply=reply,
                delivery_mood=mood,
                speech_cache_path=speech_cache,
                take_inputs=take, pickup=pickup,
                shot_weights=tuple((idx, words) for idx, _, _, words in group),
            ))
        set_audio_timeline(results)
        return results

    def _speaker(self, reply):
        if not reply:
            return self._narrator
        actor = copy.copy(self._narrator)
        actor.voice = "Charon" if actor.voice == "Sulafat" else "Sulafat"
        return actor

    @staticmethod
    def _retake(sa, actor):
        acting = {"mood": sa.delivery_mood} if studio_ai.active() and sa.delivery_mood else {}
        if sa.section == "Story" and sa.story_pickup and actor.primary_model != "maya-tamil-8bit":
            cut, end, phrase, original = sa.story_pickup
            if campaign.file_hash(sa.audio_path) != original:
                raise ValueError("Narration changed before sentence repair")
            with sa.audio_path.open("rb") as source:
                audio = AudioSegment.from_wav(source)
            pauses = detect_silence(audio, min_silence_len=220, silence_thresh=-38, seek_step=10)
            joins = (cut, end) if end < len(audio) else (cut,)
            if 0 < cut < end <= len(audio) and all(any(a <= t <= b for a, b in pauses) for t in joins):
                with tempfile.TemporaryDirectory(dir=sa.audio_path.parent) as folder:
                    replacement = Path(folder) / "phrase.wav"
                    cache = actor.synthesize(phrase, replacement, sa.section, pickup=True, **acting)
                    with replacement.open("rb") as source:
                        pickup = AudioSegment.from_wav(source)
                    joined = _join_sentence(audio[:cut], pickup)
                    if end < len(audio):
                        joined = _join_sentence(joined, audio[end:])
                    with replacement.open("wb") as target:
                        joined.export(target, format="wav")
                    replacement.replace(sa.audio_path)
                record(
                    "ENDING_PICKUP" if end == len(audio) else "INTERIOR_PICKUP",
                    segment=sa.scene_idx,
                    cut_ms=cut,
                    end_ms=end,
                    words=len(phrase.split()),
                )
                return cache
        return actor.synthesize(sa.sentence, sa.audio_path, sa.section, pickup=True, **acting)

    def repair_chapter(self, sa):
        if not self._narrator:
            raise ValueError("Recorded speech did not match; expressive chapter repair unavailable")
        actor = self._speaker(sa.reply)

        if campaign.active() and sa.take_inputs:
            name = campaign.stage("pickup", sa.take_inputs,
                lambda: self._retake(sa, actor).name,
                lambda _: [sa.audio_path], model=actor.primary_model)
            sa.speech_cache_path = actor.cache_dir / name
        else:
            sa.speech_cache_path = self._retake(sa, actor)
        sa.story_pickup = ()
        sa.pickup = True
        sa.duration_s = self._duration(sa.audio_path)
        if sa.duration_s <= 0:
            raise ValueError("Pronunciation pickup returned empty audio")
        if self._narrator.purpose == "short" and sa.section == "Hook":
            sa.duration_s = _fit_hook(sa.audio_path, sa.duration_s)

    def combine_audio(
        self, sentence_audios: List[SentenceAudio], run_id: str
    ) -> Path:
        """
        Combine per-sentence audio into a single narration track.

        Inserts short pauses between sentences and longer pauses
        between scenes.

        Returns path to combined MP3.
        """
        combined = AudioSegment.empty()
        if not sentence_audios:
            raise ValueError("Cannot combine empty narration")
        set_audio_timeline(sentence_audios)

        for sa in sentence_audios:
            try:
                with open(sa.audio_path, "rb") as recording:
                    seg = AudioSegment.from_file(recording)
                seg = _master_voice(seg)
            except Exception as e:
                raise RuntimeError(f"Cannot read narration segment {sa.audio_path.name}") from e
            sa.duration_s = len(seg) / 1000

            combined += seg
            combined += AudioSegment.silent(duration=round(sa.gap_after_s * 1000),
                                           frame_rate=seg.frame_rate)

        if len(combined) > 0:
            # Keep mastering headroom for the background score.
            if combined.max_dBFS > -3:
                combined = combined.apply_gain(-3 - combined.max_dBFS)

        out_path = self.output_dir / f"{run_id}_combined.mp3"
        combined.export(str(out_path), format="mp3", bitrate="192k")
        logger.info(f"Combined audio: {len(combined)/1000:.1f}s -> {out_path}")
        return out_path

    # ── helpers ──────────────────────────────────────────────

    @staticmethod
    def _connected_utterances(sentences: List[str]) -> List[str]:
        """Keep short dialogue together; bound requests without cutting a sentence."""
        groups, current = [], []
        for text in sentences:
            text = text.strip()
            if not text:
                continue
            if current and (len(" ".join(current + [text]).split()) > 70
                            or len(" ".join(current + [text])) > 900):
                groups.append(" ".join(current))
                current = []
            current.append(text)
        if current:
            groups.append(" ".join(current))
        return groups

    @staticmethod
    def _duration(path: Path) -> float:
        try:
            with open(path, "rb") as recording:
                return len(AudioSegment.from_file(recording)) / 1000.0
        except Exception:
            return 0.0

    def cleanup(self, run_id: str):
        """Remove temporary per-sentence audio files for a run."""
        for f in self.output_dir.glob(f"{run_id}_s*"):
            if f.suffix not in {".mp3", ".wav"}:
                continue
            try:
                f.unlink()
            except OSError:
                pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    engine = TTSEngine()
    test_scenes = [{
        "section": "Hook",
        "narration": "வணக்கம்! இது ஒரு சோதனை.",
        "sentences": ["வணக்கம்!", "இது ஒரு சோதனை."],
    }]
    audios = engine.generate_scene_audio(test_scenes, "test")
    for a in audios:
        print(f"{a.section}: {a.duration_s:.1f}s - {a.sentence[:40]}")
