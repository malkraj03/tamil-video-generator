"""
Instagram reel renderer for serialized story episodes.

Creates a 1080x1920 vertical reel with:
- expressive Tamil-English narration
- verified moving footage for every scene
- bold subtitle overlays for retention
- complete narration timed to the destination's duration window
"""

import logging
import os
import hashlib
import re
from pathlib import Path
from typing import Dict, List, Optional

from moviepy.editor import AudioFileClip, CompositeAudioClip, concatenate_videoclips

import campaign
import first_season
import pilot_motion
from production_budget import STRUCTURED
from config import (DELIVERY_VIDEO_PARAMS, INSTAGRAM_REEL_MAX_SECS, INSTAGRAM_REEL_MIN_SECS,
                    SHORT_MIN_SECS, SHORT_MAX_SECS, VIDEO_DIR, TEMP_DIR)
from shorts_engine import SHORT_HEIGHT, SHORT_WIDTH, _THEMES, _vertical_narration_clip
from video_engine import dialogue_mix, _infer_music_mood, score_cues, sound_accents
from tts_engine import TTSEngine, HookTimingError
from visual_engine import fetch_scene_videos, footage_manifest, require_motion_coverage
from caption_engine import transcribe_voice, write_srt
from release_diagnostics import record
from resilience import RejectedOutput

logger = logging.getLogger(__name__)

class ReelDurationError(ValueError):
    def __init__(self, duration):
        self.duration = duration
        super().__init__(f"Vertical narration is {duration:.1f}s; revise to the platform window without cutting the ending")


def _split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?।])\s+|\n+", text or "")
    return [p.strip() for p in parts if p.strip()]


def _episode_to_tts_scenes(episode: Dict) -> List[Dict]:
    scenes = []
    cast = episode.get("series_bible", {}).get("cast", {})
    second = list(cast)[1] if isinstance(cast, dict) and len(cast) > 1 else None
    for sc in episode.get("scenes", []):
        narration = (sc.get("narration") or "").strip()
        if not narration:
            continue
        scenes.append({
            "section": sc.get("overlay_text") or episode.get("part_title", "Episode"),
            "reply": bool(second and sc.get("speaker") == second),
            "narration": narration,
            "sentences": _split_sentences(narration),
        })
    return scenes


def render_instagram_reel(episode: Dict, run_id: str, *, purpose="story") -> Optional[Path]:
    if not campaign.active():
        return _render(episode, run_id, purpose)
    master = VIDEO_DIR / f"instagram_reel_{run_id}.mp4"

    def render():
        if not _render(episode, run_id, purpose):
            raise ValueError("No rendered media")
        return episode

    restored = campaign.stage("render", [purpose, episode, os.getenv("TAMIL_ASR_MODEL_DIR", "") != ""],
        render, lambda _: [master, master.with_suffix(".ta.srt"), master.with_suffix(".en.srt")])
    episode.update(restored)
    return master


def _render(episode, run_id, purpose):
    """Render one Instagram reel episode.

    Returns the local path to the mp4, or None if the episode is too short.
    """
    scenes = _episode_to_tts_scenes(episode)
    if purpose == "facts":
        for index, scene in enumerate(scenes):
            scene["section"] = "Hook" if index == 0 else "Explanation"
    if not scenes:
        logger.warning("Instagram reel render skipped: no scenes")
        return None

    if purpose == "story" and campaign.active():
        approved = episode.get("FINAL_APPROVED_SCRIPT", "")
        spoken = " ".join(sentence for scene in scenes for sentence in scene["sentences"])
        if not approved or approved.split() != spoken.split():
            raise RejectedOutput("Narration input differs from editorial approval")
        if pilot_motion.matches(episode):
            original = [s["narration"] for s in first_season.pilot()["scenes"]]
            lines = [s["narration"] for s in scenes]
            record("PILOT_NARRATION", script_id=campaign.digest(lines)[:16],
                   edited_scenes=[i for i, (old, new) in enumerate(zip(original, lines)) if old != new])

    queries = [sc.get("visual_query") or episode.get("theme", "cinematic drama")
               for sc in episode.get("scenes", []) if (sc.get("narration") or "").strip()]
    original = purpose == "story" and pilot_motion.matches(episode)
    def acquire():
        videos = (pilot_motion.render(TEMP_DIR / "third-bell-inserts") if original else
                  fetch_scene_videos(queries, width=SHORT_WIDTH, height=SHORT_HEIGHT, distinct=True))
        require_motion_coverage(videos, len(queries))
        return dict(paths=[str(p) for p in videos], manifest=footage_manifest(videos))

    footage = campaign.stage("visuals", [original, queries], acquire,
        lambda data: [f for p in data["paths"] for f in (Path(p), Path(p).with_suffix(".json"))])
    scene_videos = [Path(p) for p in footage["paths"]]
    require_motion_coverage(scene_videos, len(queries))
    episode["footage"] = footage_manifest(scene_videos)
    if episode["footage"] != footage["manifest"]:
        raise ValueError("Restored footage provenance mismatch")

    tts = TTSEngine(voice=os.getenv("INSTAGRAM_TTS_VOICE", "ta-IN-PallaviNeural"),
                    purpose="story" if purpose == "story" else "short",
                    category=episode.get("category", ""), topic=episode.get("topic", ""),
                    expressive_voice=episode.get("casting", {}).get("voice") or os.getenv("INSTAGRAM_GEMINI_TTS_VOICE" if purpose == "story"
                                               else "GEMINI_TTS_VOICE", "auto"))
    sentence_audios = tts.generate_scene_audio(scenes, run_id)
    if not sentence_audios:
        logger.warning("Instagram reel render skipped: no audio generated")
        return None

    # Preserve the twist and ending. Never truncate a story to fit the limit.
    if not campaign.active():
        transcribe_voice(sentence_audios, cache_dir=TEMP_DIR / "caption_cache", repair=tts.repair_chapter)
    else:
        for sa in sentence_audios:
            def recognize(sa=sa):
                transcribe_voice([sa], cache_dir=TEMP_DIR / "caption_cache", repair=tts.repair_chapter)
                return dict(duration=sa.duration_s, cues=sa.spoken_cues)
            result = campaign.stage("speech_validation", [sa.sentence, campaign.file_hash(sa.audio_path),
                bool(os.getenv("TAMIL_ASR_MODEL_DIR"))], recognize, lambda _, sa=sa: [sa.audio_path], model=STRUCTURED)
            sa.spoken_cues, sa.duration_s = result["cues"], result["duration"]
    combined_audio = tts.combine_audio(sentence_audios, run_id)
    total = sum(sa.clip_duration_s for sa in sentence_audios)
    min_secs, max_secs = ((INSTAGRAM_REEL_MIN_SECS, INSTAGRAM_REEL_MAX_SECS) if purpose == "story"
                          else (SHORT_MIN_SECS, SHORT_MAX_SECS))
    if not min_secs <= total <= max_secs:
        raise ReelDurationError(total)
    if purpose == "facts" and not 1 <= sentence_audios[0].duration_s <= 2:
        raise HookTimingError(sentence_audios[0].duration_s)
    elapsed = 0.0
    for audio in sentence_audios:
        for idx, duration in audio.visual_shots:
            episode["scenes"][idx].update(start_seconds=round(elapsed, 3), rendered_duration_seconds=round(duration, 3))
            elapsed += duration
    subtitles = [VIDEO_DIR / f"instagram_reel_{run_id}.{lang}.srt" for lang in ("ta", "en")]
    def captions():
        for target in subtitles:
            write_srt(sentence_audios, target)
        return episode["scenes"]
    campaign.stage("captions", [episode["scenes"], [sa.spoken_cues for sa in sentence_audios]],
                   captions, lambda _: subtitles)

    clips = []
    identity = episode.get("series_id") or episode.get("category") or episode["part_title"]
    theme = _THEMES[int(hashlib.sha256(identity.encode()).hexdigest(), 16) % len(_THEMES)]
    if original:
        theme = dict(theme, accent=(250, 182, 87), label="ORIGINAL FICTION")
    for sa in sentence_audios:
        clips.append(_vertical_narration_clip(
            scene_videos, sa, theme, SHORT_WIDTH, SHORT_HEIGHT,
            scenes=episode["scenes"] if purpose == "facts" else None, opening=episode.get("thumbnail_text")))

    video = concatenate_videoclips(clips, method="compose")
    mood_text = f"{episode.get('theme', '')} {episode.get('part_title', '')}"
    mood = _infer_music_mood(mood_text)
    if purpose != "story" and mood == "cinematic":
        mood = "playful"
    cues = score_cues(sentence_audios, episode["scenes"], mood)
    if purpose == "story" and len(cues) == 1:
        duration, color = cues[0]
        ending = sentence_audios[-1].visual_shots[-1][1]
        cues = [(duration - ending, color), (ending, "silence" if color != "silence" else mood)]
    mix = dialogue_mix(combined_audio, video.duration, mood, run_id, cues,
                       sound_accents(sentence_audios, episode["scenes"]))
    narration = AudioFileClip(str(mix))
    video = video.set_audio(CompositeAudioClip([narration]).set_duration(video.duration))

    out_path = VIDEO_DIR / f"instagram_reel_{run_id}.mp4"
    logger.info(f"Rendering Instagram reel: {total:.0f}s -> {out_path}")
    video.write_videofile(
        str(out_path),
        fps=30,
        codec="libx264",
        audio_codec="aac",
        audio_bitrate="192k",
        audio_fps=48000,
        ffmpeg_params=DELIVERY_VIDEO_PARAMS,
        verbose=False,
        logger=None,
        threads=2,
        preset="medium",
    )
    video.close()
    narration.close()
    for c in clips:
        c.close()
    tts.cleanup(run_id)
    if mix != combined_audio:
        mix.unlink(missing_ok=True)
    from quality_control import master_video_audio
    master_video_audio(out_path)

    size_mb = out_path.stat().st_size / (1024 * 1024)
    logger.info(f"Instagram reel rendered: {out_path} ({size_mb:.1f} MB)")
    return out_path
