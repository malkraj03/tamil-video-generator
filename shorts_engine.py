"""
Shorts Engine - auto-generates a vertical (9:16) YouTube Short from the
most engaging opening segment of a long-form video.

Reuses the per-sentence TTS audio and scene visuals already produced by the
main pipeline, so no extra API calls are needed (free tier friendly).

The complete opening must include its payoff and fit the Shorts limit.

Output: videos/short_<run_id>.mp4 (1080x1920, 30fps).
"""

import logging
import math
from dataclasses import replace
from functools import lru_cache
import random
from pathlib import Path
from typing import List, Optional

import numpy as np
from moviepy.editor import (
    AudioFileClip, CompositeVideoClip, CompositeAudioClip,
    ImageClip, VideoFileClip, concatenate_videoclips,
)
from moviepy.video.fx import all as vfx
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from config import (
    DELIVERY_VIDEO_PARAMS, CHANNEL_HANDLE, TEMP_DIR, VIDEO_DIR, VIDEO_FPS, SHORT_MAX_SECS,
)
from tts_engine import SentenceAudio, TTSEngine, set_audio_timeline
from video_engine import _caption_lines, _find_font, _lens_matte, _wrap, _THEMES, dialogue_mix, _infer_music_mood

logger = logging.getLogger(__name__)

SHORT_WIDTH = 1080
SHORT_HEIGHT = 1920


def _font(size: int) -> ImageFont.FreeTypeFont:
    return _find_font(size)


def _vertical_bg(video_path: Optional[Path], image_path: Optional[Path],
                 sa: SentenceAudio, theme: dict, dur: float, w: int, h: int,
                 with_captions=False, *, synchronized=False):
    """Keep the full picture unobscured unless a captioned preview is requested."""
    if not video_path or not Path(video_path).is_file():
        raise ValueError("A vertical narrated shot requires motion footage")
    # Try video background first
    if video_path and Path(video_path).exists():
        try:
            clip = VideoFileClip(str(video_path), audio=False)
            if synchronized and clip.duration + .02 < dur:
                raise ValueError("Timed animation shorter than the verified scene")
            if not synchronized and clip.duration < dur:
                clip = clip.fx(vfx.loop, duration=dur)
            max_start = max(0.0, clip.duration - dur)
            start_at = random.uniform(0.0, max_start) if not synchronized and max_start > 0.5 else 0.0
            clip = clip.set_duration(dur) if synchronized else clip.subclip(start_at, start_at + dur)
            clip = _crop_vertical(clip, w, h)
        except Exception as e:
            raise RuntimeError(f"Required vertical footage cannot be decoded: {video_path}") from e
    else:
        clip = None

    if clip is None:
        try:
            img = Image.open(image_path).convert("RGB") if image_path and Path(image_path).exists() else None
        except Exception:
            img = None
        if img is None:
            img = Image.new("RGB", (w, h), (15, 15, 40))
        img = _fit_cover(img, w, h)
        img = ImageEnhance.Brightness(img).enhance(0.62)
        img = ImageEnhance.Contrast(img).enhance(1.15)
        img = ImageEnhance.Color(img).enhance(1.08)
        tmp = TEMP_DIR / f"short_bg_{random.randint(0, 99999)}.png"
        img.save(str(tmp))
        clip = ImageClip(str(tmp)).set_duration(dur)
        zoom = random.uniform(1.08, 1.16)
        max_dx = max(0, int(w * (zoom - 1)))
        max_dy = max(0, int(h * (zoom - 1)))
        start_x = random.randint(0, max_dx) if max_dx else 0
        end_x = random.randint(0, max_dx) if max_dx else 0
        start_y = random.randint(0, max_dy) if max_dy else 0
        end_y = random.randint(0, max_dy) if max_dy else 0
        clip = clip.resize(zoom)
        clip = clip.set_position(lambda t: (
            -int(start_x + (end_x - start_x) * (t / dur)),
            -int(start_y + (end_y - start_y) * (t / dur)),
        ))
        clip = CompositeVideoClip([clip], size=(w, h))

    if not with_captions:
        return clip.set_duration(dur)
    matte_clip = _vertical_matte(w, h).set_duration(dur)
    from caption_engine import caption_clip
    ov_clip = caption_clip(sa, lambda page: _make_short_subtitle(page, theme, w, h))
    return CompositeVideoClip([clip, matte_clip, ov_clip], size=(w, h)).set_duration(dur)


def _explain_motion(shot, scene, duration, theme, w, h):
    """Animate the sourced image itself. Never generate a chart or infer a new claim."""
    beat = scene.get("beat")
    zoom = {"hook": .12, "curiosity": .06, "discovery": .10, "surprise": .16, "payoff": .08}.get(beat)
    if zoom is None:
        return shot
    camera = scene.get("camera", "").casefold()
    pan = -1 if "left" in camera else 1 if "right" in camera else 0
    pull = beat == "payoff" or "pull back" in camera

    def frame(get_frame, t):
        u = min(1., max(0., t/duration))
        progress = u*u*(3-2*u)
        amount = zoom * (1-progress if pull else progress)
        if beat == "surprise":
            amount = zoom * min(1, t/.24) * (1-.6*progress)
        dx, dy = amount*w/2, amount*h/2
        shift = pan * dx * (2*progress-1)
        image = Image.fromarray(get_frame(t)).resize(
            (w, h), Image.Resampling.BICUBIC, box=(dx+shift, dy, w-dx+shift, h-dy))
        return np.asarray(image)

    return shot.fl(frame)


def _vertical_caption_pages(sa, width):
    """Split only the painted text inside its measured cue, never the bilingual sidecars."""
    from caption_engine import caption_pages
    font, limit = _font(40), int(width * .76)
    pages = []
    for text, duration in caption_pages(sa):
        lines = _wrap(text, font, limit)
        if len(lines) <= 2:
            pages.append((text, duration))
            continue
        count = math.ceil(len(lines) / 2)
        if duration / count < .12:
            raise ValueError("Insufficient time for readable vertical captions")
        if count == 2:
            words = text.split()
            # Prefer a clause boundary over leaving the last word alone for half the cue.
            cuts = sorted(range(1, len(words)), key=lambda j: (
                min(j, len(words)-j) < 2, not words[j-1].endswith((".", "?", "!", ",", ";")),
                abs(2*j-len(words))))
            for cut in cuts:
                left, right = " ".join(words[:cut]), " ".join(words[cut:])
                if max(len(_wrap(part, font, limit)) for part in (left, right)) <= 2:
                    first = max(.12, min(duration-.12, duration*cut/len(words)))
                    pages.extend(((left, first), (right, duration-first)))
                    break
            else:
                raise ValueError("Caption cannot fit two pages")
            continue
        for i in range(count):
            pages.append((" ".join(lines[2*i:2*i+2]), duration / count))
    return pages


def _vertical_narration_clip(scene_videos, sa, theme, w, h, *, scenes=None, synchronized=()):
    shots = []
    for idx, duration in sa.visual_shots:
        shot = _vertical_bg(scene_videos[idx], None, sa, theme, duration, w, h, with_captions=False,
                            synchronized=idx in synchronized)
        if scenes and idx not in synchronized:
            shot = _explain_motion(shot, scenes[idx], duration, theme, w, h)
        shots.append(shot)
    return concatenate_videoclips(shots, method="compose").set_duration(sa.clip_duration_s)


def _crop_vertical(clip, w: int, h: int):
    """Centre-crop a landscape clip to vertical 9:16 by scaling to cover."""
    cw, ch = clip.w, clip.h
    scale = max(w / cw, h / ch)
    if abs(scale - 1) > 0.01:
        clip = clip.resize(scale)
    nw, nh = clip.w, clip.h
    x1 = (nw - w) // 2
    y1 = (nh - h) // 2
    return clip.crop(x1=x1, y1=y1, x2=x1 + w, y2=y1 + h)


def _fit_cover(img, tw: int, th: int):
    iw, ih = img.size
    scale = max(tw / iw, th / ih)
    img = img.resize((int(iw * scale), int(ih * scale)), Image.LANCZOS)
    left = (img.size[0] - tw) // 2
    top = (img.size[1] - th) // 2
    return img.crop((left, top, left + tw, top + th))


@lru_cache(maxsize=2)
def _vertical_matte(w, h):
    return ImageClip(np.array(_lens_matte(w, h)), transparent=True)


def _make_short_subtitle(sa: SentenceAudio, theme: dict, w: int, h: int) -> Image.Image:
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if not sa.sentence.strip():
        return overlay
    draw = ImageDraw.Draw(overlay)

    f_sub = _font(max(18, round(w * .052)))
    # Leave clearance for the Reels/Shorts right-hand action buttons.
    safe_width = int(w * .76)
    lines = _wrap(sa.sentence, f_sub, safe_width)
    while (len(lines) > 2 or any(f_sub.getlength(line) > safe_width for line in lines)) and f_sub.size > 40:
        f_sub = _font(f_sub.size - 2)
        lines = _wrap(sa.sentence, f_sub, safe_width)

    if len(lines) > 2 or any(f_sub.getlength(line) > safe_width for line in lines):
        raise ValueError("Spoken caption exceeds two readable vertical lines")
    _caption_lines(draw, lines, f_sub, w * .46, h * .655)
    label = theme.get("label", "ILLUSTRATIVE FOOTAGE")
    outline = dict(anchor="mm", stroke_width=max(1, round(w*.002)), stroke_fill="#090e17")
    draw.text((w*.46, h*.585), label, font=_font(round(w*.029)), fill=tuple(theme["accent"]), **outline)
    draw.text((w*.46, h*.735), CHANNEL_HANDLE, font=_font(round(w*.025)),
              fill=(255, 255, 255, 185), **outline)

    return overlay


def _complete_opening(audios):
    """Only cut at the scripted mini-explainer's ending, never at the time limit."""
    selected = []
    for sa in audios:
        section = sa.section.strip().casefold()
        if section not in ("hook", "introduction"):
            break
        selected.append(replace(sa))
    sections = [sa.section.strip().casefold() for sa in selected]
    if not sections or sections[0] != "hook" or sections[-1] != "introduction":
        return []
    set_audio_timeline(selected)
    return selected if 15 <= sum(sa.clip_duration_s for sa in selected) <= SHORT_MAX_SECS else []


def generate_short(
    sentence_audios: List[SentenceAudio],
    scene_images: List,
    scene_videos: List,
    title: str,
    run_id: str,
) -> Optional[Path]:
    """Generate a vertical Short from the opening segment of the long-form.

    Returns the path to the Short MP4, or None if there isn't enough material.
    """
    if not sentence_audios:
        logger.warning("Short: no sentence audios available")
        return None

    theme = random.choice(_THEMES)

    selected = _complete_opening(sentence_audios)
    if not selected:
        logger.warning("Short: no complete hook and payoff within 15-%ss; skip this facts cut", SHORT_MAX_SECS)
        return None

    total = sum(sa.clip_duration_s for sa in selected)
    logger.info(f"Short: {len(selected)} sentences, {total:.0f}s")
    from caption_engine import write_srt
    if all(sa.spoken_cues for sa in selected):
        write_srt(selected, VIDEO_DIR / f"short_{run_id}.ta.srt")
    write_srt(selected, VIDEO_DIR / f"short_{run_id}.en.srt")
    audio_path = TTSEngine(provider="edge").combine_audio(selected, f"{run_id}_short")

    # Build vertical clips
    clips = []
    for sa in selected:
        clips.append(_vertical_narration_clip(scene_videos, sa, theme, SHORT_WIDTH, SHORT_HEIGHT))

    video = concatenate_videoclips(clips, method="compose")

    # Audio: concatenate the selected sentence audios with small gaps
    mix = dialogue_mix(audio_path, video.duration, _infer_music_mood(title), f"{run_id}_short",
                       destination="shorts")
    narration = AudioFileClip(str(mix))
    video = video.set_audio(CompositeAudioClip([narration]).set_duration(video.duration))

    out_path = VIDEO_DIR / f"short_{run_id}.mp4"
    logger.info(f"Rendering Short: {total:.0f}s -> {out_path}")
    video.write_videofile(
        str(out_path), fps=VIDEO_FPS, codec="libx264", audio_codec="aac",
        audio_bitrate="192k", audio_fps=48000,
        ffmpeg_params=DELIVERY_VIDEO_PARAMS,
        verbose=False, logger=None, threads=2, preset="medium",
    )
    video.close()
    narration.close()
    for c in clips:
        c.close()
    audio_path.unlink(missing_ok=True)
    if mix != audio_path:
        mix.unlink(missing_ok=True)
    from quality_control import master_video_audio
    master_video_audio(out_path)

    logger.info(f"Short rendered: {out_path} "
                f"({out_path.stat().st_size / 1e6:.1f} MB)")
    return out_path
