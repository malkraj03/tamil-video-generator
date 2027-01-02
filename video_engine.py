"""
Video Engine - composes the final MP4 from scene images, narration
audio, subtitles, and background music.

Uses Pillow for frame generation and moviepy for assembly.
Produces a professional-looking video with:
  - Clean footage with separate subtitle files
  - Ken Burns (slow zoom) on scene images
  - Intro and outro cards
  - Background music mixed under narration
"""

import logging
import hashlib
import os
import random
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

import numpy as np
from moviepy.editor import CompositeVideoClip, ImageClip, VideoFileClip
from moviepy.video.fx import all as vfx
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, features

from model_routing import RouteWindow
from config import (
    AUDIO_DIR, PROJECT_ROOT, TEMP_DIR, VIDEO_DIR,
    CHANNEL_NAME, CHANNEL_HANDLE, LONG_OUTRO_SECONDS, DELIVERY_VIDEO_PARAMS,
)
from studio_score import write_score
from tts_engine import SentenceAudio

logger = logging.getLogger(__name__)

# ── font helper ──────────────────────────────────────────────

@lru_cache(maxsize=64)
def _find_font(size: int = 40) -> ImageFont.FreeTypeFont:
    # Distro Tamil-only faces can load successfully but map all Latin letters
    # to .notdef. Use a full bilingual face, not the first installed font.
    if not features.check_feature("raqm"):
        raise RuntimeError("Tamil typesetting requires Pillow with RAQM shaping")
    font = ImageFont.truetype(str(PROJECT_ROOT / "assets/fonts/NotoSansTamil.ttf"), size,
                              layout_engine=ImageFont.Layout.RAQM)
    font.set_variation_by_axes([650, 100])
    return font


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


@lru_cache(maxsize=3)
def _lens_matte(w, h):
    """Soft edge falloff and a local contrast band, without dimming the subject."""
    y, x = np.mgrid[0:1:257j, 0:1:257j]
    portrait = h > w
    radius = ((x - .5) * 1.55)**2 + ((y - .42) * 1.35)**2
    edges = 48 * np.clip(radius, 0, 1)**2
    band = 116 * np.exp(-((y - (.655 if portrait else .87)) / .115)**2)
    alpha = Image.fromarray((edges + band).astype("uint8"))
    matte = Image.new("RGBA", (w, h), (4, 10, 18))
    matte.putalpha(alpha.resize((w, h), Image.Resampling.BICUBIC))
    return matte


def _caption_lines(draw, lines, font, cx, cy):
    step = round(font.size * 1.45)
    stroke = max(1, round(font.size * .065))
    for i, line in enumerate(lines):
        left, top, right, bottom = draw.textbbox((0, 0), line, font=font)
        y = cy + (i - (len(lines) - 1) / 2) * step
        xy = (round(cx - (left + right) / 2), round(y - (top + bottom) / 2))
        draw.text(xy, line, font=font, fill="#fffaf0", stroke_width=stroke, stroke_fill="#090e17")


def _camera_filter(scene, frames, fps):
    """Sample a moving rectangle at subpixel precision before adding typography."""
    move = scene.get("direction", scene).get("camera", "").partition(":")[0].strip().casefold()
    if frames < 2 or move not in ("push in", "pull back", "pan left", "pan right"):
        return ""
    # Limit travel on brief inserts; ease to rest at the cut.
    margin = min(.04, .014 * (frames - 1) / fps)
    u = f"(0.5-0.5*cos(PI*on/{frames-1}))"
    if move in ("pull back", "pan left"):
        u = f"(1-{u})"
    if move.startswith("pan"):
        left, right, inset = f"{2*margin}*{u}", f"{2*margin}*(1-{u})", str(margin)
    else:
        left = right = inset = f"{margin}*{u}"
    return (f",perspective=x0=W*{left}:y0=H*{inset}:x1=W*(1-{right}):y1=H*{inset}"
            f":x2=W*{left}:y2=H*(1-{inset}):x3=W*(1-{right}):y3=H*(1-{inset})"
            ":eval=frame:interpolation=cubic")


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


def dialogue_mix(narration, duration, mood, run_id, cues=None, accents=(), destination="youtube"):
    """Mix the same recorded voice and sample-aligned score on either route."""
    window = RouteWindow("score", ["ducked_music", "quiet_music"])
    bed = TEMP_DIR / f"{run_id}_bed.wav"
    mix = TEMP_DIR / f"{run_id}_dialogue.wav"
    try:
        write_score(bed, duration, cues or [(duration, mood)], accents, destination)
        filters = {
            "ducked_music": "[0:a]asplit[voice][key];[key]apad[keypad];[1:a]volume=0.09[bed];"
                            "[bed][keypad]sidechaincompress=threshold=0.035:ratio=4:attack=18:release=300[duck];"
                            "[voice][duck]amix=inputs=2:duration=longest:normalize=0[mix]",
            "quiet_music": "[1:a]volume=0.035[bed];[0:a][bed]amix=inputs=2:duration=longest:normalize=0[mix]",
        }
        for route in window.routes:
            try:
                subprocess.run([
                    "ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(narration), "-i", str(bed),
                    "-filter_complex", filters[route], "-map", "[mix]", "-t", str(duration),
                    "-ar", "48000", "-ac", "2", "-c:a", "pcm_s24le", str(mix),
                ], check=True, timeout=300)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                if route == window.routes[-1]:
                    raise
                logger.warning("Audio mix failed; retrying with the same narration and score")
                continue
            window.success(route)
            return mix
    finally:
        bed.unlink(missing_ok=True)


def score_cues(audios, scenes, default):
    cues = []
    for audio in audios:
        for idx, duration in audio.visual_shots:
            sc = scenes[idx].get("direction", scenes[idx]) if scenes else {}
            cue = str(sc.get("music", "")).lower()
            if any(w in cue for w in ("silence", "room tone only", "no music")):
                mood = "silence"
            elif any(w in cue for w in ("percussion", "thriller", "heartbeat", "tension")):
                mood = "tension"
            elif any(w in cue for w in ("suspense", "ominous", "dread", "drone", "horror", "mystery")):
                mood = "mystery"
            elif any(w in cue for w in ("playful", "plucked", "light pulse")):
                mood = "playful"
            elif any(w in cue for w in ("piano", "gentle", "warm", "tender")):
                mood = "cinematic"
            else:
                mood = default
            if (os.getenv("STUDIO_MODE") == "local" and duration >= 3 and mood != "silence"
                    and (sc.get("beat") in ("surprise", "callback")
                         or getattr(audio, "delivery_mood", "") == "discover")):
                # Give the reveal a breath without moving the narration or picture.
                cues.append((.45, "silence"))
                duration -= .45
            if (getattr(audio, "delivery_mood", "") == "invite" and idx == audio.visual_shots[-1][0]
                    and duration > .65 and mood != "silence"):
                cues.extend([(duration-.6, mood), (.6, "silence")])
            elif cues and cues[-1][1] == mood:
                cues[-1] = (cues[-1][0] + duration, mood)
            else:
                cues.append((duration, mood))
    return cues


def sound_accents(audios, scenes):
    accents, elapsed = [], 0.
    for audio in audios:
        for idx, seconds in audio.visual_shots:
            scene = scenes[idx] if scenes else {}
            cue = str(scene.get("direction", scene).get("sound_effect", "")).casefold().strip()
            if cue in {"bell", "single bell", "brass strike", "soft chime", "soft tap", "clock tick"}:
                accents.append((elapsed, 880 if cue not in {"soft tap", "clock tick"} else 240))
            elif cue in {"surf", "ocean waves", "rain", "wind", "heartbeat"}:
                accents.append((elapsed, ("surf" if cue == "ocean waves" else cue, seconds)))
            elapsed += seconds
    return accents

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
        theme = _THEMES[int(hashlib.sha256(title.encode()).hexdigest(), 16) % len(_THEMES)]
        scene_videos = scene_videos or []
        if any(self._scene_video(idx, scene_videos) is None
               for sa in sentence_audios for idx, _ in sa.visual_shots):
            raise ValueError("Every narrated shot requires motion footage")

        narration_path = AUDIO_DIR / f"{run_id}_combined.mp3"
        out_path = VIDEO_DIR / f"tamil_video_{run_id}.mp4"
        with tempfile.TemporaryDirectory(dir=TEMP_DIR) as work:
            root = Path(work)
            def encode(args):
                subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                                "-filter_threads", "1", "-filter_complex_threads", "1", *args],
                               cwd=root, check=True, timeout=900)

            segments = []
            cursor = 0.0
            # Round absolute timeline boundaries, not individual durations:
            # otherwise fractional frames drift away from narration and SRT.
            for sa in sentence_audios:
                for idx, duration in sa.visual_shots:
                    first = round(cursor * self.fps)
                    cursor += duration
                    last = round(cursor * self.fps)
                    if last <= first:
                        continue
                    target = f"shot-{len(segments)}.mp4"
                    logger.info("Rendering %s: %d frames", target, last - first)
                    camera = "" if os.getenv("STUDIO_MODE") == "local" else _camera_filter(
                        scenes[idx] if idx < len(scenes) else {}, last-first, self.fps)
                    filters = (f"fps={self.fps},scale={self.w}:{self.h}:force_original_aspect_ratio=increase:"
                               f"flags=lanczos,crop={self.w}:{self.h},setsar=1{camera}")
                    window = RouteWindow("encoder", ["normal", "low_resource"])
                    for profile in window.routes:
                        threads = "2" if profile == "normal" else "1"
                        try:
                            encode(["-stream_loop", "-1", "-threads", threads, "-i", str(Path(scene_videos[idx]).resolve()),
                                    "-vf", filters,
                                    "-an", "-frames:v", str(last - first), "-c:v", "libx264", "-threads", threads,
                                    "-preset", "medium", *DELIVERY_VIDEO_PARAMS, target])
                        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                            if profile == window.routes[-1]:
                                raise
                            logger.warning("Shot encode interrupted; retrying this shot with alternate encoder settings")
                            continue
                        window.success(profile)
                        break
                    segments.append(target)
            self._make_outro(theme).save(root / "outro.png")
            encode(["-loop", "1", "-framerate", str(self.fps), "-i", "outro.png", "-t", str(LONG_OUTRO_SECONDS),
                    "-vf", f"fade=in:d=0.5,fade=out:st={LONG_OUTRO_SECONDS-.5}:d=0.5,setsar=1",
                    "-c:v", "libx264", "-threads", "2", *DELIVERY_VIDEO_PARAMS, "outro.mp4"])
            segments.append("outro.mp4")
            (root / "segments.txt").write_text("".join(f"file '{s}'\n" for s in segments))
            total = round(cursor * self.fps) / self.fps + LONG_OUTRO_SECONDS
            mood = _infer_music_mood(title)
            mix = dialogue_mix(narration_path, total, mood, run_id, score_cues(sentence_audios, scenes, mood),
                               sound_accents(sentence_audios, scenes))
            try:
                encode(["-f", "concat", "-safe", "1", "-i", "segments.txt", "-i", str(mix.resolve()),
                        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-af", "apad", "-t", str(total),
                        "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k",
                        "-movflags", "+faststart", "final.mp4"])
                (root / "final.mp4").replace(out_path)
            finally:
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
        overlay = _lens_matte(self.w, self.h).copy()
        draw = ImageDraw.Draw(overlay)
        scale = self.w / 1920
        f_label = _find_font(round(28 * scale))
        label = {"hook": "01   புதிர்", "introduction": "02   முதல் தடயம்",
                 "background": "03   பின்னணி", "main content part 1": "04   தேடல்",
                 "main content part 2": "05   சோதனை", "deep dive": "06   நுணுக்கம்",
                 "conclusion": "07   விடை"}.get((sa.section or "").casefold(), sa.section or "கதை")
        edge = round(64 * scale)
        outline = dict(stroke_width=max(1, round(2 * scale)), stroke_fill="#090e17")
        draw.text((edge, edge), label, font=f_label, fill=tuple(theme["accent"]), **outline)
        brand = _find_font(round(23 * scale))
        draw.text((self.w-edge, edge), "விளக்கக் காட்சிகள்", anchor="ra", font=brand, fill="white", **outline)
        draw.text((self.w-edge, self.h-edge//2), CHANNEL_HANDLE, anchor="rb", font=brand,
                  fill=(255, 255, 255, 190), **outline)

        limit = round(self.w * .91)
        for size in (48, 44, 40):
            f_sub = _find_font(round(size * scale))
            lines = _wrap(sa.sentence, f_sub, limit)
            if len(lines) <= 2 and all(f_sub.getlength(line) <= limit for line in lines):
                break
        else:
            raise ValueError("Spoken caption exceeds documentary safe area")
        _caption_lines(draw, lines, f_sub, self.w / 2, self.h * .87)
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
                             theme: dict, dur: float, with_captions=False):
        """Build a sentence clip using a stock video as the background.

        The video is trimmed/looped to `dur`, resized to cover the frame,
        and optionally composited with the subtitle.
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
