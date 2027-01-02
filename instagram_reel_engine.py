"""
Instagram reel renderer for serialized story episodes.

Creates a 1080x1920 vertical reel with:
- expressive Tamil-English narration
- verified moving footage for every scene
- independent Tamil and English subtitle tracks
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
import cinematic
import first_season
import pilot_motion
import studio_ai
import science_motion
import vertical_motion
from audience_quality import require_report
from config import (DELIVERY_VIDEO_PARAMS, PICTURE_VERSION, INSTAGRAM_REEL_MAX_SECS, INSTAGRAM_REEL_MIN_SECS,
                    SHORT_MIN_SECS, SHORT_MAX_SECS, VIDEO_DIR, TEMP_DIR)
from shorts_engine import SHORT_HEIGHT, SHORT_WIDTH, _THEMES, _vertical_narration_clip
from video_engine import dialogue_mix, _infer_music_mood, score_cues, sound_accents
from tts_engine import TTSEngine, HookTimingError
from visual_engine import footage_manifest, require_motion_coverage
from natural_speech import staging_voice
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
            "emotion": sc.get("emotion", ""),
            "beat": sc.get("beat"),
            "narration": narration,
            "sentences": _split_sentences(narration),
        })
    return scenes


def render_instagram_reel(episode: Dict, run_id: str, *, purpose="story") -> Optional[Path]:
    if not campaign.active() and not studio_ai.active():
        return _render(episode, run_id, purpose)
    master = VIDEO_DIR / f"instagram_reel_{run_id}.mp4"

    def render():
        if not _render(episode, run_id, purpose):
            raise ValueError("No rendered media")
        return episode

    restored = campaign.stage("render", [PICTURE_VERSION, purpose, episode, os.getenv("TAMIL_ASR_MODEL_DIR", "") != ""],
        render, lambda _: [master, master.with_suffix(".ta.srt"), master.with_suffix(".en.srt")])
    episode.update(restored)
    return master


def _render(episode, run_id, purpose):
    """Render one Instagram reel episode.

    Returns the local path to the mp4, or None if the episode is too short.
    """
    scenes = _episode_to_tts_scenes(episode)
    if purpose in ("facts", "explainer", "comedy"):
        for index, scene in enumerate(scenes):
            scene["section"] = "Hook" if index == 0 else ("Story" if purpose == "comedy" else "Explanation")
            if purpose == "comedy":
                scene["reply"] = episode["scenes"][index]["speaker"] == "visitor"
            else:
                scene["reply"] = False
        if purpose == "comedy" and studio_ai.active():
            voices = studio_ai.policy()["voices"]
            if voices["Charon"].strip().casefold() == voices["Sulafat"].strip().casefold():
                raise RejectedOutput("Comedy needs two distinct qualified speakers")
    if not scenes:
        logger.warning("Instagram reel render skipped: no scenes")
        return None

    if campaign.active() or studio_ai.active():
        approved = episode.get("FINAL_APPROVED_SCRIPT", "")
        spoken = " ".join(sentence for scene in scenes for sentence in scene["sentences"])
        if not isinstance(approved, str) or not approved or approved.split() != spoken.split():
            raise RejectedOutput("Narration input differs from editorial approval")
        if purpose == "story" and pilot_motion.matches(episode):
            original = [s["narration"] for s in first_season.pilot()["scenes"]]
            lines = [s["narration"] for s in scenes]
            record("PILOT_NARRATION", script_id=campaign.digest(lines)[:16],
                   edited_scenes=[i for i, (old, new) in enumerate(zip(original, lines)) if old != new])

    require_report(episode.get("editorial_review", {}), episode["scenes"], purpose in ("facts", "explainer"))
    native = (vertical_motion.character_plan(episode) if purpose in ("story", "comedy")
              else science_motion.lunar_plan(episode))
    plan = vertical_motion.directed_plan(episode["scenes"], native)
    if len(plan) != len(scenes):
        raise RejectedOutput("Illustration and spoken scene counts disagree")
    blocking = cinematic.plan(episode["scenes"], portrait=True,
                              explainer=purpose in ("facts", "explainer")) if studio_ai.active() else None
    if blocking:
        episode["cinematic_shots"] = blocking

    def footage_for(key, generate):
        def acquire():
            videos = generate()
            require_motion_coverage(videos, len(plan))
            return dict(paths=[str(p) for p in videos], manifest=footage_manifest(videos))

        footage = campaign.stage("visuals", key, acquire,
            lambda data: [f for p in data["paths"] for f in (Path(p), Path(p).with_suffix(".json"))])
        videos = [Path(p) for p in footage["paths"]]
        require_motion_coverage(videos, len(plan))
        episode["footage"] = footage_manifest(videos)
        if episode["footage"] != footage["manifest"]:
            raise ValueError("Restored footage provenance mismatch")
        return videos

    voice = episode.get("casting", {}).get("voice") or os.getenv(
        "INSTAGRAM_GEMINI_TTS_VOICE" if purpose == "story" else "GEMINI_TTS_VOICE", "auto")
    if purpose in ("facts", "explainer") and studio_ai.active():
        voice = studio_ai.explainer_voice()
        episode["narrator_slot"] = voice
    elif purpose == "facts" and campaign.active():
        voice = staging_voice("short")
    tts = TTSEngine(voice=os.getenv("INSTAGRAM_TTS_VOICE", "ta-IN-PallaviNeural"),
                    purpose="story" if purpose == "story" else "short",
                    category=episode.get("category", ""), topic=episode.get("topic", ""),
                    expressive_voice=voice)
    sentence_audios = tts.generate_scene_audio(scenes, run_id)
    if not sentence_audios:
        logger.warning("Instagram reel render skipped: no audio generated")
        return None

    # Preserve the twist and ending. Never truncate a story to fit the limit.
    transcribe_voice(sentence_audios, cache_dir=TEMP_DIR / "caption_cache", repair=tts.repair_chapter)
    combined_audio = tts.combine_audio(sentence_audios, run_id)
    total = sum(sa.clip_duration_s for sa in sentence_audios)
    min_secs, max_secs = ((INSTAGRAM_REEL_MIN_SECS, INSTAGRAM_REEL_MAX_SECS) if purpose in ("story", "explainer")
                          else (SHORT_MIN_SECS, SHORT_MAX_SECS))
    if not min_secs <= total <= max_secs:
        raise ReelDurationError(total)
    if purpose != "story" and not 1 <= sentence_audios[0].duration_s <= 2:
        raise HookTimingError(sentence_audios[0].duration_s)
    chapters = [vertical_motion.align(sa, plan) for sa in sentence_audios]
    audio_keys = [(campaign.file_hash(sa.audio_path), sa.gap_after_s) for sa in sentence_audios]
    key = ["directed-motion", PICTURE_VERSION, plan, chapters, audio_keys, blocking]
    if blocking:
        scene_videos = footage_for(key, lambda: cinematic.render(blocking, sentence_audios, portrait=True))
    else:
        scene_videos = footage_for(key, lambda: vertical_motion.render(
            TEMP_DIR / "character-motion" / campaign.digest(key), sentence_audios, chapters))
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
    if purpose in ("story", "comedy"):
        theme = dict(theme, accent=(250, 182, 87), label="கற்பனைக் கதை")
    elif purpose in ("facts", "explainer"):
        theme = dict(theme, accent=(96, 232, 212), label="விளக்கப் படம் / அளவுப்படி அல்ல")
    for sa in sentence_audios:
        clip = _vertical_narration_clip(
            scene_videos, sa, theme, SHORT_WIDTH, SHORT_HEIGHT,
            scenes=episode["scenes"] if purpose in ("facts", "explainer") else None,
            synchronized=range(len(plan)))
        if studio_ai.active() and clips:
            previous = episode["scenes"][sa.scene_idx - 1]
            transition = str(previous.get("transition", "")).casefold()
            if "fade" in transition and "crossfade" not in transition:
                # Dip through black at a chapter boundary, never overlap speech
                # or shift the measured subtitle timeline.
                fade = min(.18, clip.duration / 10, clips[-1].duration / 10)
                clips[-1] = clips[-1].fadeout(fade)
                clip = clip.fadein(fade)
        clips.append(clip)

    video = concatenate_videoclips(clips, method="compose")
    mood_text = f"{episode.get('theme', '')} {episode.get('part_title', '')}"
    mood = _infer_music_mood(mood_text)
    if purpose != "story" and mood == "cinematic":
        mood = "playful"
    cues = score_cues(sentence_audios, episode["scenes"], mood)
    if purpose == "story" and len(cues) == 1 and cues[0][1] != "silence":
        duration, color = cues[0]
        ending = sentence_audios[-1].visual_shots[-1][1]
        if duration > ending:
            cues = [(duration - ending, color), (ending, "silence")]
    mix = dialogue_mix(combined_audio, video.duration, mood, run_id, cues,
                       sound_accents(sentence_audios, episode["scenes"]),
                       "instagram" if purpose in ("story","explainer") else "shorts")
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
