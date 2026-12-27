"""
Shorts Engine - auto-generates a vertical (9:16) YouTube Short from the
most engaging opening segment of a long-form video.

Reuses the per-sentence TTS audio and scene visuals already produced by the
main pipeline, so no extra API calls are needed (free tier friendly).

The Short targets 40-60 seconds (the Hook + first main-content sentences),
which is the optimal length for Shorts retention and subscriber conversion.

Output: videos/short_<run_id>.mp4 (1080x1920, 30fps).
"""

import logging
import math
from dataclasses import replace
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
    DELIVERY_VIDEO_PARAMS, CHANNEL_HANDLE, TEMP_DIR, VIDEO_DIR, VIDEO_FPS,
)
from tts_engine import SentenceAudio, TTSEngine, set_audio_timeline
from video_engine import _find_font, _wrap, _THEMES, dialogue_mix, _infer_music_mood

logger = logging.getLogger(__name__)

SHORT_WIDTH = 1080
SHORT_HEIGHT = 1920
SHORT_TARGET_SECS = 50  # aim for ~50s Shorts


def _font(size: int) -> ImageFont.FreeTypeFont:
    return _find_font(size)


def _vertical_bg(video_path: Optional[Path], image_path: Optional[Path],
                 sa: SentenceAudio, theme: dict, dur: float, w: int, h: int,
                 with_captions=True, *, synchronized=False):
    """Build one vertical sentence clip with a blur-fill background.

    If a stock video is available, it is centre-cropped to 9:16 and used as
    the background (darkened). Otherwise a still image is used with a Ken
    Burns zoom. Falls back to a gradient.
    """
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
            clip = clip.fx(vfx.colorx, 0.9)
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

    matte = _make_vertical_matte(theme, w, h)
    mtmp = TEMP_DIR / f"short_matte_{random.randint(0, 99999)}.png"
    matte.save(str(mtmp))
    matte_clip = ImageClip(str(mtmp), transparent=True).set_duration(dur)
    if not with_captions:
        return CompositeVideoClip([clip, matte_clip], size=(w, h)).set_duration(dur)
    from caption_engine import caption_clip
    ov_clip = caption_clip(sa, lambda page: _make_short_subtitle(page, theme, w, h))
    return CompositeVideoClip([clip, matte_clip, ov_clip], size=(w, h)).set_duration(dur)


def _beat_card(text, theme, w):
    """Small transparent strip, outside the face and subtitle areas."""
    size = int(w * .052)
    while size >= int(w * .034):
        font = _font(size)
        lines = _wrap(text, font, int(w * .72))
        if len(lines) <= 2 and all(font.getlength(line) <= w * .72 for line in lines):
            break
        size -= 2
    else:
        raise ValueError("Opening or beat text exceeds the vertical safe area")
    height = int(size * (1.6 * len(lines) + .8))
    image = Image.new("RGBA", (int(w * .8), height))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, image.width-1, height-1), radius=size//3, fill=(10, 17, 21, 216))
    draw.rectangle((0, size//3, size//7, height-size//3), fill=tuple(theme["accent"]))
    for i, line in enumerate(lines):
        draw.text((int(w*.04), int(size*(.3+i*1.6))), line, font=font, fill="white")
    return ImageClip(np.array(image), transparent=True)


def _explain_motion(shot, scene, duration, theme, w, h):
    """Animate the sourced image itself. Never generate a chart or infer a new claim."""
    beat = scene.get("beat")
    zoom = {"hook": .12, "curiosity": .06, "discovery": .10, "surprise": .16, "payoff": .08}.get(beat)
    if zoom is None:
        return shot
    camera = scene.get("camera", "").casefold()
    pan = -1 if "left" in camera else 1 if "right" in camera else 0
    pull = beat == "payoff" or "pull back" in camera
    color = tuple(theme["accent"])

    def frame(get_frame, t):
        u = min(1., max(0., t/duration))
        progress = u*u*(3-2*u)
        amount = zoom * (1-progress if pull else progress)
        if beat == "surprise":
            amount = zoom * min(1, t/.24) * (1-.6*progress)
        dx, dy = int(amount*w/2), int(amount*h/2)
        shift = round(pan * dx * (2*progress-1))
        image = Image.fromarray(get_frame(t)).crop((dx+shift, dy, w-dx+shift, h-dy))
        image = image.resize((w,h), Image.Resampling.BILINEAR)
        draw = ImageDraw.Draw(image, "RGBA")
        # A moving underline tracks the beat, not a numerical statistic.
        y = round(.106*h)
        x = round(.07*w)
        stop = x + round(.74*w)
        draw.line((x, y, stop, y), fill=(0,0,0,108), width=8)
        draw.line((x, y, x+round((stop-x)*u), y), fill=color, width=6)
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
        for i in range(count):
            pages.append((" ".join(lines[2*i:2*i+2]), duration / count))
    return pages


def _vertical_narration_clip(scene_videos, sa, theme, w, h, *, scenes=None, opening=None, synchronized=()):
    from caption_engine import caption_clip
    shots = []
    for idx, duration in sa.visual_shots:
        shot = _vertical_bg(scene_videos[idx], None, sa, theme, duration, w, h, with_captions=False,
                            synchronized=idx in synchronized)
        if scenes:
            if idx not in synchronized:
                shot = _explain_motion(shot, scenes[idx], duration, theme, w, h)
            text = opening if idx == 0 else scenes[idx].get("overlay_text")
            if text:
                # Reveal a clue, then clear it. Keep motion and recorded speech continuous.
                parts = max(1, math.ceil(duration / 4))
                length = duration / parts
                start = 0 if idx == 0 or parts == 1 else length
                def position(t, span=length):
                    entry = max(0, 1-t/.28)**3
                    exit_offset = max(0, 1-(span-t)/.24)**3
                    return (int(w*(.07-.045*entry)), int(h*(.13-.03*exit_offset)))
                card = _beat_card(text, theme, w).set_position(position)
                card = card.set_start(start).set_duration(length)
                if parts >= 3 and idx not in synchronized:
                    # Alternate a closer view of the moving subject with its wider context.
                    def detail(get_frame, t, interval=length):
                        frame = get_frame(t)
                        if int(t / interval) % 2 == 0:
                            return frame
                        dx, dy = w // 20, h // 20
                        return np.asarray(Image.fromarray(frame[dy:h-dy, dx:w-dx]).resize((w, h), Image.Resampling.BICUBIC))
                    shot = shot.fl(detail)
                shot = CompositeVideoClip([shot, card], size=(w, h)).set_duration(duration)
        shots.append(shot)
    background = concatenate_videoclips(shots, method="compose")
    captions = caption_clip(sa, lambda page: _make_short_subtitle(page, theme, w, h),
                            pages=_vertical_caption_pages(sa, w))
    return CompositeVideoClip([background, captions], size=(w, h)).set_duration(sa.clip_duration_s)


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


def _make_vertical_matte(theme: dict, w: int, h: int) -> Image.Image:
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    # Keep the subject visible; only shade the lower caption region.
    for y in range(int(h * .55), h):
        alpha = int(95 * (y / h - .55) / .45)
        draw.line([(0, y), (w, y)], fill=(0, 0, 0, alpha))
    return overlay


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
    line_h = int(f_sub.size * 1.45)
    total_h = len(lines) * line_h
    y_start = int(h * 0.61)

    label = theme.get("label", "ILLUSTRATIVE FOOTAGE")
    f_label = _font(36)
    lb = draw.textbbox((0, 0), label, font=f_label)
    lw = lb[2] - lb[0]
    draw.rounded_rectangle(
        [(54, y_start - 92), (54 + lw + 44, y_start - 28)],
        radius=18, fill=(0, 0, 0, 185), outline=(*theme["accent"], 255), width=2,
    )
    draw.text((76, y_start - 79), label, fill=(*theme["accent"], 255), font=f_label)

    pad = 26
    shadow_box = [(50, y_start - pad + 12), (w - 38, y_start + total_h + pad + 14)]
    draw.rounded_rectangle(shadow_box, radius=28, fill=(0, 0, 0, 95))
    box = [(38, y_start - pad), (w - 50, y_start + total_h + pad)]
    draw.rounded_rectangle(box, radius=28, fill=(0, 0, 0, 190), outline=(*theme["accent"], 180), width=3)
    draw.rectangle([(38, y_start - pad), (56, y_start + total_h + pad)], fill=(*theme["accent"], 255))

    y = y_start
    for ln in lines:
        bbox = draw.textbbox((0, 0), ln, font=f_sub)
        tw = bbox[2] - bbox[0]
        x = int(w * .06) + (safe_width - tw) // 2
        for dx, dy in [(4, 4), (-4, 4), (4, -4), (-4, -4), (0, 5)]:
            draw.text((x + dx, y + dy), ln, fill=(0, 0, 0, 235), font=f_sub)
        draw.text((x, y), ln, fill=(255, 245, 160, 255), font=f_sub)
        y += line_h

    f_wm = _font(28)
    wm = CHANNEL_HANDLE
    wb = draw.textbbox((0, 0), wm, font=f_wm)
    ww = wb[2] - wb[0]
    draw.rounded_rectangle(
        [(w // 2 - ww // 2 - 26, h - 118), (w // 2 + ww // 2 + 26, h - 64)],
        radius=18, fill=(0, 0, 0, 125),
    )
    draw.text((w // 2 - ww // 2, h - 108), wm, fill=(255, 255, 255, 195), font=f_wm)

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
    return selected if 15 <= sum(sa.clip_duration_s for sa in selected) <= 60 else []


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
        logger.warning("Short: no complete hook and payoff within 15-60s; skip this facts cut")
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
    mix = dialogue_mix(audio_path, video.duration, _infer_music_mood(title), f"{run_id}_short")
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
