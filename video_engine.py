"""
Video Engine - composes the final MP4 from scene images, narration
audio, subtitles, and background music.

Uses Pillow for frame generation and moviepy for assembly.
Produces a professional-looking video with:
  - Per-sentence subtitle overlays burned into frames
  - Ken Burns (slow zoom) on scene images
  - Darkened image backgrounds for text readability
  - Intro and outro cards
  - Background music mixed under narration
"""

import logging
import math
import os
import random
import struct
import subprocess
import wave
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
from moviepy.editor import (
    AudioFileClip, CompositeAudioClip, CompositeVideoClip,
    ImageClip, VideoFileClip, concatenate_videoclips,
)
from moviepy.video.fx import all as vfx
from PIL import Image, ImageDraw, ImageEnhance, ImageFont
from pydub import AudioSegment
from pydub.effects import compress_dynamic_range, normalize
from pydub.generators import Sine

from config import (
    AUDIO_DIR, FONT_PATHS, STOCK_VIDEO_DIR, TEMP_DIR, THUMBNAIL_DIR,
    VIDEO_DIR, VIDEO_FPS, VIDEO_HEIGHT, VIDEO_WIDTH, STOCK_VIDEO_MAX_CLIP_SECS,
    CHANNEL_NAME, CHANNEL_HANDLE, LONG_OUTRO_SECONDS, DELIVERY_VIDEO_PARAMS,
)
from tts_engine import SentenceAudio

logger = logging.getLogger(__name__)

# ── font helper ──────────────────────────────────────────────

def _find_font(size: int = 40) -> ImageFont.FreeTypeFont:
    for p in FONT_PATHS:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    try:
        import subprocess
        r = subprocess.run(["fc-match", "--format=%{file}", "sans"],
                           capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return ImageFont.truetype(r.stdout.strip(), size)
    except Exception:
        pass
    return ImageFont.load_default()


# ── text helpers ─────────────────────────────────────────────

def _wrap(text: str, font: ImageFont.FreeTypeFont, max_w: int) -> List[str]:
    dummy = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    words = text.split()
    lines, cur = [], []
    for w in words:
        test = " ".join(cur + [w])
        tw = dummy.textbbox((0, 0), test, font=font)[2]
        if tw > max_w and cur:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    return lines


def _draw_centered(draw, text, y, font, color, width):
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    x = max(0, (width - tw) // 2)
    draw.text((x, y), text, fill=color, font=font)


# ── background music generator ───────────────────────────────

def _infer_music_mood(text: str) -> str:
    text = (text or "").lower()
    if any(k in text for k in ["mystery", "unsolved", "secret", "void", "dark", "crime"]):
        return "mystery"
    if any(k in text for k in ["space", "astronomy", "universe", "cosmic", "galaxy", "planet"]):
        return "cosmic"
    if any(k in text for k in ["history", "ancient", "empire", "king", "temple", "civilization"]):
        return "heritage"
    if any(k in text for k in ["ai", "technology", "digital", "scam", "cyber", "war"]):
        return "tension"
    return "cinematic"


def _generate_ambient_music(duration_s: float, out_path: Path, mood: str = "cinematic"):
    sr = 22050
    samples = int(sr * duration_s)
    t = np.linspace(0, duration_s, samples, dtype=np.float32, endpoint=False)
    profiles = {
        "cinematic": {"tones": [(65, 0.12), (98, 0.09), (147, 0.07), (220, 0.04)], "mod": 0.045, "shimmer": 330, "shimmer_amp": 0.018, "beat": 0.0, "beat_amp": 0.0},
        "mystery": {"tones": [(55, 0.14), (82, 0.10), (123, 0.07), (165, 0.05)], "mod": 0.032, "shimmer": 247, "shimmer_amp": 0.014, "beat": 0.0, "beat_amp": 0.0},
        "cosmic": {"tones": [(73, 0.11), (110, 0.09), (146, 0.07), (220, 0.05)], "mod": 0.022, "shimmer": 392, "shimmer_amp": 0.020, "beat": 0.0, "beat_amp": 0.0},
        "heritage": {"tones": [(98, 0.12), (147, 0.09), (196, 0.07), (262, 0.04)], "mod": 0.030, "shimmer": 294, "shimmer_amp": 0.012, "beat": 0.0, "beat_amp": 0.0},
        "tension": {"tones": [(60, 0.12), (90, 0.09), (135, 0.07), (180, 0.05)], "mod": 0.065, "shimmer": 360, "shimmer_amp": 0.012, "beat": 0.18, "beat_amp": 0.012},
    }
    profile = profiles.get(mood, profiles["cinematic"])
    left = np.zeros(samples, dtype=np.float32)
    right = np.zeros(samples, dtype=np.float32)
    for freq, amp in profile["tones"]:
        left += amp * np.sin(2 * np.pi * freq * t)
        right += amp * np.sin(2 * np.pi * (freq * 1.01) * t + np.pi / 7)
    shimmer_l = profile["shimmer_amp"] * np.sin(2 * np.pi * profile["shimmer"] * t)
    shimmer_r = profile["shimmer_amp"] * np.sin(2 * np.pi * (profile["shimmer"] * 0.985) * t + np.pi / 5)
    mod = 0.72 + 0.28 * np.sin(2 * np.pi * profile["mod"] * t)
    left = (left + shimmer_l) * mod
    right = (right + shimmer_r) * mod
    if profile["beat"] > 0:
        beat = np.maximum(0, np.sin(2 * np.pi * profile["beat"] * t)) ** 2
        left += beat * profile["beat_amp"]
        right += beat * profile["beat_amp"] * 0.9
    fade = min(int(sr * 3), samples // 2)
    left[:fade] *= np.linspace(0, 1, fade)
    right[:fade] *= np.linspace(0, 1, fade)
    left[-fade:] *= np.linspace(1, 0, fade)
    right[-fade:] *= np.linspace(1, 0, fade)
    stereo = np.stack([left, right], axis=1)
    stereo = np.clip(stereo, -1, 1)
    pcm = (stereo * 32767).astype(np.int16)
    wav_path = out_path.with_suffix(".wav")
    with wave.open(str(wav_path), "w") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    seg = AudioSegment.from_wav(str(wav_path))
    seg = compress_dynamic_range(seg, threshold=-28.0, ratio=2.0, attack=12, release=160)
    seg = normalize(seg, headroom=4.0)
    seg.export(str(out_path), format="mp3", bitrate="192k")
    wav_path.unlink(missing_ok=True)
    logger.info(f"Generated ambient music: {duration_s:.0f}s ({mood})")


# ── color themes ─────────────────────────────────────────────

def dialogue_mix(narration, duration, mood, run_id):
    """Return a dialogue-led stereo mix, or the original voice if scoring fails."""
    bed = TEMP_DIR / f"{run_id}_bed.mp3"
    mix = TEMP_DIR / f"{run_id}_dialogue.m4a"
    try:
        _generate_ambient_music(duration, bed, mood=mood)
        subprocess.run([
            "ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(narration), "-i", str(bed),
            "-filter_complex",
            "[0:a]asplit[voice][key];[key]apad[keypad];[1:a]volume=0.09[bed];"
            "[bed][keypad]sidechaincompress=threshold=0.035:ratio=4:attack=18:release=300[duck];"
            "[voice][duck]amix=inputs=2:duration=longest:normalize=0[mix]",
            "-map", "[mix]", "-t", str(duration), "-ar", "48000", "-ac", "2",
            "-c:a", "aac", "-b:a", "192k", str(mix),
        ], check=True, timeout=300)
        return mix
    except Exception as exc:
        logger.warning("Score unavailable (%s); preserving original narration", type(exc).__name__)
        return narration
    finally:
        bed.unlink(missing_ok=True)

_THEMES = [
    {"title": (255, 215, 0), "text": (255, 255, 255), "sub_bg": (0, 0, 0, 180), "accent": (100, 149, 237)},
    {"title": (50, 255, 150), "text": (220, 255, 240), "sub_bg": (0, 0, 0, 180), "accent": (0, 200, 150)},
    {"title": (255, 200, 100), "text": (255, 230, 220), "sub_bg": (0, 0, 0, 180), "accent": (255, 100, 80)},
    {"title": (100, 200, 255), "text": (220, 240, 255), "sub_bg": (0, 0, 0, 180), "accent": (50, 150, 255)},
    {"title": (200, 150, 255), "text": (240, 230, 255), "sub_bg": (0, 0, 0, 180), "accent": (180, 100, 255)},
]


# ── main class ───────────────────────────────────────────────

class VideoEngine:
    """Compose final MP4 from images, audio, and metadata."""

    def __init__(self):
        import config
        self.w = config.VIDEO_WIDTH
        self.h = config.VIDEO_HEIGHT
        self.fps = config.VIDEO_FPS
        self._temp: List[str] = []

    # ── public API ───────────────────────────────────────────

    def compose(
        self,
        sentence_audios: List[SentenceAudio],
        scene_images: List[Path],
        scenes: List[dict],
        title: str,
        run_id: str,
        scene_videos: List = None,
    ) -> Path:
        """
        Build the final video.

        Args:
            sentence_audios: per-sentence TTS data (from tts_engine)
            scene_images: one background image per scene (from visual_engine)
            scenes: screenplay scenes list
            title: video title for intro card
            run_id: unique identifier
            scene_videos: optional list of stock video clip paths per scene
                (None entries fall back to images)

        Returns:
            Path to final MP4.
        """
        theme = random.choice(_THEMES)
        scene_videos = scene_videos or []
        if any(self._scene_video(idx, scene_videos) is None
               for sa in sentence_audios for idx, _ in sa.visual_shots):
            raise ValueError("Every narrated shot requires motion footage")

        # 1. Build per-sentence video clips
        clips = []

        # Scene clips
        for sa in sentence_audios:
            dur = sa.clip_duration_s
            from caption_engine import caption_clip
            shots = [
                self._video_sentence_clip(self._scene_video(idx, scene_videos),
                                          sa, theme, shot_dur, with_captions=False)
                for idx, shot_dur in sa.visual_shots
            ]
            moving = concatenate_videoclips(shots, method="compose")
            subtitles = caption_clip(sa, lambda page: self._make_subtitle_overlay(page, theme))
            clip = CompositeVideoClip([moving, subtitles], size=(self.w, self.h)).set_duration(dur)
            clips.append(clip)

        # Outro card
        outro_img = self._make_outro(theme)
        outro_clip = self._img_clip(outro_img, LONG_OUTRO_SECONDS, fade=True)
        clips.append(outro_clip)

        # 2. Concatenate
        video = concatenate_videoclips(clips, method="compose")

        # 3. Audio: narration + background music
        narration_path = AUDIO_DIR / f"{run_id}_combined.mp3"
        total_dur = video.duration
        mix = dialogue_mix(narration_path, total_dur, _infer_music_mood(title), run_id)
        narration_audio = AudioFileClip(str(mix))
        final_audio = CompositeAudioClip([narration_audio])
        video = video.set_audio(final_audio.set_duration(total_dur))

        # 4. Render
        out_path = VIDEO_DIR / f"tamil_video_{run_id}.mp4"
        logger.info(f"Rendering video: {total_dur:.0f}s -> {out_path}")
        video.write_videofile(
            str(out_path),
            fps=self.fps,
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

        # Cleanup
        video.close()
        narration_audio.close()
        for c in clips:
            c.close()
        self._cleanup()
        if mix != narration_path:
            mix.unlink(missing_ok=True)
        from quality_control import master_video_audio
        master_video_audio(out_path)

        file_mb = out_path.stat().st_size / (1024 * 1024)
        logger.info(f"Video rendered: {out_path} ({file_mb:.1f} MB)")
        return out_path

    # ── frame builders ───────────────────────────────────────

    def _make_intro(self, title: str, theme: dict) -> Image.Image:
        img = Image.new("RGB", (self.w, self.h), (10, 10, 35))
        draw = ImageDraw.Draw(img)
        f_big = _find_font(72)
        f_med = _find_font(48)
        f_sm = _find_font(32)

        # Decorative lines
        draw.line([(self.w // 4, 260), (3 * self.w // 4, 260)],
                  fill=theme["accent"], width=3)
        _draw_centered(draw, CHANNEL_NAME, 300, f_big,
                       theme["title"], self.w)

        # Episode title (wrapped)
        lines = _wrap(title, f_med, self.w - 200)
        y = 420
        for ln in lines[:3]:
            _draw_centered(draw, ln, y, f_med, theme["text"], self.w)
            y += 65

        draw.line([(self.w // 4, self.h - 260), (3 * self.w // 4, self.h - 260)],
                  fill=theme["accent"], width=3)
        _draw_centered(draw, "Subscribe & Like", self.h - 220, f_sm,
                       theme["accent"], self.w)
        _draw_centered(draw, CHANNEL_HANDLE, self.h - 170, f_sm,
                       theme["text"], self.w)
        return img

    def _make_outro(self, theme: dict) -> Image.Image:
        img = Image.new("RGB", (self.w, self.h), (10, 10, 35))
        draw = ImageDraw.Draw(img)
        f_big = _find_font(90)
        f_med = _find_font(50)
        f_sm = _find_font(36)

        _draw_centered(draw, "நன்றி!", self.h // 2 - 130, f_big,
                       theme["title"], self.w)
        _draw_centered(draw, "Thank You for Watching!", self.h // 2 - 10,
                       f_med, theme["text"], self.w)
        _draw_centered(draw, "Like | Subscribe | Share | Comment",
                       self.h // 2 + 80, f_sm, theme["accent"], self.w)
        return img

    def _make_sentence_frame(
        self,
        bg_path: Path,
        sa: SentenceAudio,
        theme: dict,
    ) -> Image.Image:
        """Build one frame: darkened background + section label + subtitle."""
        try:
            bg = Image.open(bg_path).convert("RGB")
            bg = self._fit_cover_image(bg)
            bg = ImageEnhance.Brightness(bg).enhance(0.54)
            bg = ImageEnhance.Contrast(bg).enhance(1.18)
            bg = ImageEnhance.Color(bg).enhance(1.08)
        except Exception:
            bg = Image.new("RGB", (self.w, self.h), (15, 15, 40))

        bg = bg.convert("RGBA")
        matte = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(matte)
        draw.rectangle([(0, 0), (self.w, int(self.h * 0.20))], fill=(0, 0, 0, 70))
        draw.rectangle([(0, int(self.h * 0.62)), (self.w, self.h)], fill=(0, 0, 0, 110))
        draw.ellipse(
            [int(self.w * 0.08), int(self.h * 0.05), int(self.w * 0.92), int(self.h * 0.88)],
            fill=(*theme["accent"], 26),
        )
        draw.rounded_rectangle(
            [(32, 32), (self.w - 32, self.h - 32)],
            radius=28,
            outline=(*theme["accent"], 42),
            width=2,
        )
        bg = Image.alpha_composite(bg, matte)
        overlay = self._make_subtitle_overlay(sa, theme)
        bg = Image.alpha_composite(bg, overlay).convert("RGB")
        return bg

    def _make_subtitle_overlay(self, sa: SentenceAudio, theme: dict) -> Image.Image:
        """Build a transparent RGBA overlay with the section label + subtitle.

        Used both for burning into static image frames and for compositing
        over stock video clips.
        """
        overlay = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        f_label = _find_font(28)
        label = (sa.section or "STORY").upper()
        label_bbox = draw.textbbox((0, 0), label, font=f_label)
        label_w = label_bbox[2] - label_bbox[0]
        label_h = label_bbox[3] - label_bbox[1]
        chip = [(42, 34), (42 + label_w + 42, 34 + label_h + 24)]
        draw.rounded_rectangle(chip, radius=18, fill=(0, 0, 0, 155), outline=(*theme["accent"], 230), width=2)
        draw.text((63, 47), label, fill=(*theme["accent"], 255), font=f_label)

        f_brand = _find_font(22)
        brand = "ILLUSTRATIVE FOOTAGE"
        brand_bbox = draw.textbbox((0, 0), brand, font=f_brand)
        brand_w = brand_bbox[2] - brand_bbox[0]
        brand_h = brand_bbox[3] - brand_bbox[1]
        brand_box = [(self.w - brand_w - 94, 38), (self.w - 42, 38 + brand_h + 18)]
        draw.rounded_rectangle(brand_box, radius=16, fill=(0, 0, 0, 120))
        draw.text((brand_box[0][0] + 20, 47), brand, fill=(255, 255, 255, 200), font=f_brand)

        f_sub = _find_font(40)
        lines = _wrap(sa.sentence, f_sub, self.w - 180)
        line_h = 55
        sub_h = len(lines) * line_h + 54
        sub_y = self.h - sub_h - 68

        shadow_box = [(66, sub_y + 10), (self.w - 54, sub_y + sub_h + 12)]
        draw.rounded_rectangle(shadow_box, radius=22, fill=(0, 0, 0, 95))
        box = [(54, sub_y), (self.w - 66, sub_y + sub_h)]
        draw.rounded_rectangle(box, radius=22, fill=(0, 0, 0, 178), outline=(*theme["accent"], 190), width=3)
        draw.rectangle([(54, sub_y), (72, sub_y + sub_h)], fill=(*theme["accent"], 255))

        y = sub_y + 24
        for ln in lines:
            bbox = draw.textbbox((0, 0), ln, font=f_sub)
            tw = bbox[2] - bbox[0]
            x = (self.w - tw) // 2
            for dx, dy in [(4, 4), (-4, 4), (4, -4), (-4, -4)]:
                draw.text((x + dx, y + dy), ln, fill=(0, 0, 0, 235), font=f_sub)
            draw.text((x, y), ln, fill=(255, 255, 255, 255), font=f_sub)
            y += line_h

        f_wm = _find_font(24)
        wm_text = CHANNEL_HANDLE
        wm_bbox = draw.textbbox((0, 0), wm_text, font=f_wm)
        wm_w = wm_bbox[2] - wm_bbox[0]
        wm_h = wm_bbox[3] - wm_bbox[1]
        wm_box = [(self.w - wm_w - 84, self.h - wm_h - 42), (self.w - 28, self.h - 24)]
        draw.rounded_rectangle(wm_box, radius=14, fill=(0, 0, 0, 120))
        draw.text((wm_box[0][0] + 18, wm_box[0][1] + 7), wm_text, fill=(255, 255, 255, 165), font=f_wm)

        return overlay

    # ── helpers ──────────────────────────────────────────────

    def _fit_cover_image(self, img: Image.Image) -> Image.Image:
        iw, ih = img.size
        scale = max(self.w / iw, self.h / ih)
        nw, nh = int(iw * scale), int(ih * scale)
        img = img.resize((nw, nh), Image.LANCZOS)
        left = (nw - self.w) // 2
        top = (nh - self.h) // 2
        return img.crop((left, top, left + self.w, top + self.h))

    def _scene_bg(self, scene_idx: int, images: List[Path]) -> Path:
        """Pick the background image for a scene index."""
        if not images:
            return Path("/dev/null")
        idx = min(scene_idx, len(images) - 1)
        return images[idx]

    def _scene_video(self, scene_idx: int, videos: List) -> Optional[Path]:
        """Pick the stock video for a scene index, or None."""
        if not videos:
            return None
        idx = min(scene_idx, len(videos) - 1)
        v = videos[idx]
        if v is None:
            return None
        p = Path(v)
        return p if p.exists() else None

    def _video_sentence_clip(self, video_path: Path, sa: SentenceAudio,
                             theme: dict, dur: float, with_captions=True):
        """Build a sentence clip using a stock video as the background.

        The video is trimmed/looped to `dur`, resized to cover the frame,
        darkened for subtitle readability, with the subtitle overlaid.
        """
        try:
            clip = VideoFileClip(str(video_path), audio=False)
        except Exception as e:
            raise RuntimeError(f"Required motion clip cannot be decoded: {video_path}") from e

        # Loop or trim to the needed duration
        if clip.duration < dur:
            clip = clip.fx(vfx.loop, duration=dur)
        max_start = max(0.0, clip.duration - dur)
        start_at = random.uniform(0.0, max_start) if max_start > 0.5 else 0.0
        clip = clip.subclip(start_at, start_at + dur)

        # Resize to cover the target frame (crop excess)
        clip = self._resize_cover(clip, self.w, self.h)

        # Darken for subtitle readability
        clip = clip.fx(vfx.colorx, 0.9)
        if not with_captions:
            return clip.set_duration(dur)

        # Build transparent subtitle overlay and composite
        from caption_engine import caption_clip
        overlay_clip = caption_clip(sa, lambda page: self._make_subtitle_overlay(page, theme))
        return CompositeVideoClip([clip, overlay_clip], size=(self.w, self.h)).set_duration(dur)

    def _resize_cover(self, clip, tw: int, th: int):
        """Resize a video clip to cover tw x th, cropping the excess."""
        cw, ch = clip.w, clip.h
        scale = max(tw / cw, th / ch)
        if scale > 1.01 or scale < 0.99:
            clip = clip.resize(scale)
        nw, nh = clip.w, clip.h
        x1 = (nw - tw) // 2
        y1 = (nh - th) // 2
        clip = clip.crop(x1=x1, y1=y1, x2=x1 + tw, y2=y1 + th)
        return clip

    def _img_clip(self, img: Image.Image, duration: float, fade: bool = False,
                  transparent: bool = False, ken_burns: bool = False):
        """Convert PIL Image to a moviepy ImageClip."""
        tmp = TEMP_DIR / f"frame_{id(img)}_{random.randint(0,99999)}.png"
        img.save(str(tmp))
        self._temp.append(str(tmp))
        clip = ImageClip(str(tmp), transparent=transparent).set_duration(duration)
        if fade:
            clip = clip.fadein(0.5).fadeout(0.5)
        if ken_burns and duration > 1:
            zoom = random.uniform(1.08, 1.14)
            max_dx = max(0, int(self.w * (zoom - 1)))
            max_dy = max(0, int(self.h * (zoom - 1)))
            start_x = random.randint(0, max_dx) if max_dx else 0
            end_x = random.randint(0, max_dx) if max_dx else 0
            start_y = random.randint(0, max_dy) if max_dy else 0
            end_y = random.randint(0, max_dy) if max_dy else 0
            # Start overscanned so panning cannot expose black edges.
            clip = clip.resize(zoom)
            clip = clip.set_position(lambda t: (
                -int(start_x + (end_x - start_x) * (t / duration)),
                -int(start_y + (end_y - start_y) * (t / duration)),
            ))
            clip = CompositeVideoClip([clip], size=(self.w, self.h))
        return clip

    def _cleanup(self):
        for f in self._temp:
            try:
                os.remove(f)
            except OSError:
                pass
        self._temp.clear()
