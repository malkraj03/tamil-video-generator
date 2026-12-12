"""
Instagram reel renderer for serialized story episodes.

Creates a 1080x1920 vertical reel with:
- scene-based Tamil narration (edge-tts)
- stock video motion backgrounds where available
- bold subtitle overlays for retention
- mild pacing suitable for 1-2 minute episodic storytelling
"""

import logging
import os
import random
import re
from pathlib import Path
from typing import Dict, List, Optional

from moviepy.editor import AudioFileClip, CompositeAudioClip, concatenate_videoclips

from config import AUDIO_DIR, INSTAGRAM_REEL_MAX_SECS, INSTAGRAM_REEL_MIN_SECS, VIDEO_DIR, TEMP_DIR
from shorts_engine import SHORT_HEIGHT, SHORT_WIDTH, _THEMES, _vertical_narration_clip
from video_engine import _generate_ambient_music, _infer_music_mood
from tts_engine import TTSEngine
from visual_engine import fetch_scene_images, fetch_scene_videos, require_motion_coverage
from caption_engine import translate_captions, write_srt

logger = logging.getLogger(__name__)

class ReelDurationError(ValueError):
    def __init__(self, duration):
        self.duration = duration
        super().__init__(f"Reel narration is {duration:.1f}s; revise to 60–120s without cutting the ending")


def _split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?।])\s+|\n+", text or "")
    return [p.strip() for p in parts if p.strip()]


def _episode_to_tts_scenes(episode: Dict) -> List[Dict]:
    scenes = []
    for sc in episode.get("scenes", []):
        narration = (sc.get("narration") or "").strip()
        if not narration:
            continue
        scenes.append({
            "section": sc.get("overlay_text") or episode.get("part_title", "Episode"),
            "narration": narration,
            "sentences": _split_sentences(narration),
        })
    return scenes


def render_instagram_reel(episode: Dict, run_id: str) -> Optional[Path]:
    """Render one Instagram reel episode.

    Returns the local path to the mp4, or None if the episode is too short.
    """
    scenes = _episode_to_tts_scenes(episode)
    if not scenes:
        logger.warning("Instagram reel render skipped: no scenes")
        return None

    queries = [sc.get("visual_query") or episode.get("theme", "cinematic drama")
               for sc in episode.get("scenes", []) if (sc.get("narration") or "").strip()]
    scene_videos = fetch_scene_videos(queries, width=SHORT_WIDTH, height=SHORT_HEIGHT)
    require_motion_coverage(scene_videos, len(queries))
    # Thumbnail/preview fallback only; all narrated shots require footage.
    scene_images = []

    tts = TTSEngine(voice=os.getenv("INSTAGRAM_TTS_VOICE", "ta-IN-PallaviNeural"),
                    purpose="story",
                    expressive_voice=os.getenv("INSTAGRAM_GEMINI_TTS_VOICE", "auto"))
    sentence_audios = tts.generate_scene_audio(scenes, run_id)
    if not sentence_audios:
        logger.warning("Instagram reel render skipped: no audio generated")
        return None

    # Preserve the twist and ending. Never truncate a story to fit the limit.
    total = sum(sa.clip_duration_s for sa in sentence_audios)
    if not INSTAGRAM_REEL_MIN_SECS <= total <= INSTAGRAM_REEL_MAX_SECS:
        raise ReelDurationError(total)
    translate_captions(sentence_audios, cache_dir=TEMP_DIR / "caption_cache")
    combined_audio = tts.combine_audio(sentence_audios, run_id)
    write_srt(sentence_audios, VIDEO_DIR / f"instagram_reel_{run_id}.en.srt")
    if total < INSTAGRAM_REEL_MIN_SECS:
        logger.warning(
            f"Instagram reel too short ({total:.0f}s < {INSTAGRAM_REEL_MIN_SECS}s)"
        )
        return None

    clips = []
    theme = random.choice(_THEMES)
    for sa in sentence_audios:
        clips.append(_vertical_narration_clip(scene_videos, sa, theme, SHORT_WIDTH, SHORT_HEIGHT))

    video = concatenate_videoclips(clips, method="compose")
    narration = AudioFileClip(str(combined_audio))
    music_path = AUDIO_DIR / f"{run_id}_ig_music.mp3"
    mood_text = f"{episode.get('theme', '')} {episode.get('part_title', '')}"
    _generate_ambient_music(video.duration, music_path, mood=_infer_music_mood(mood_text))
    music = AudioFileClip(str(music_path)).volumex(0.07)
    video = video.set_audio(CompositeAudioClip([music.set_duration(video.duration), narration]).set_duration(video.duration))

    out_path = VIDEO_DIR / f"instagram_reel_{run_id}.mp4"
    logger.info(f"Rendering Instagram reel: {total:.0f}s -> {out_path}")
    video.write_videofile(
        str(out_path),
        fps=30,
        codec="libx264",
        audio_codec="aac",
        audio_bitrate="192k",
        audio_fps=48000,
        bitrate="8000k",
        ffmpeg_params=["-pix_fmt", "yuv420p", "-movflags", "+faststart"],
        verbose=False,
        logger=None,
        threads=2,
        preset="medium",
    )
    video.close()
    narration.close()
    music.close()
    for c in clips:
        c.close()
    tts.cleanup(run_id)
    music_path.unlink(missing_ok=True)
    from quality_control import master_video_audio
    master_video_audio(out_path)

    size_mb = out_path.stat().st_size / (1024 * 1024)
    logger.info(f"Instagram reel rendered: {out_path} ({size_mb:.1f} MB)")
    return out_path
