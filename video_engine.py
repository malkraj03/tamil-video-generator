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
import subprocess
import tempfile
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from moviepy.editor import CompositeVideoClip, ImageClip, VideoFileClip
from moviepy.video.fx import all as vfx
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, features

from caption_engine import caption_pages
from model_routing import RouteWindow
from config import (
    AUDIO_DIR, PROJECT_ROOT, TEMP_DIR, VIDEO_DIR,
    CHANNEL_NAME, CHANNEL_HANDLE, LONG_OUTRO_SECONDS, DELIVERY_VIDEO_PARAMS,
)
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
    profiles = {
        "playful": {"tones": [(147, .08), (220, .06), (294, .04)], "mod": .65, "shimmer": 440,
                    "shimmer_amp": .012, "beat": 1.8, "beat_amp": .015},
        "cinematic": {"tones": [(65, 0.12), (98, 0.09), (147, 0.07), (220, 0.04)], "mod": 0.045, "shimmer": 330, "shimmer_amp": 0.018, "beat": 0.0, "beat_amp": 0.0},
        "mystery": {"tones": [(55, 0.14), (82, 0.10), (123, 0.07), (165, 0.05)], "mod": 0.032, "shimmer": 247, "shimmer_amp": 0.014, "beat": 0.0, "beat_amp": 0.0},
        "cosmic": {"tones": [(73, 0.11), (110, 0.09), (146, 0.07), (220, 0.05)], "mod": 0.022, "shimmer": 392, "shimmer_amp": 0.020, "beat": 0.0, "beat_amp": 0.0},
        "heritage": {"tones": [(98, 0.12), (147, 0.09), (196, 0.07), (262, 0.04)], "mod": 0.030, "shimmer": 294, "shimmer_amp": 0.012, "beat": 0.0, "beat_amp": 0.0},
        "tension": {"tones": [(60, 0.12), (90, 0.09), (135, 0.07), (180, 0.05)], "mod": 0.065, "shimmer": 360, "shimmer_amp": 0.012, "beat": 0.18, "beat_amp": 0.012},
    }
    profile = profiles.get(mood, profiles["cinematic"])
    channels = []
    for right in (False, True):
        tones = [(amp, freq * (1.01 if right else 1), "PI/7" if right else "0")
                 for freq, amp in profile["tones"]]
        tones.append((profile["shimmer_amp"], profile["shimmer"] * (.985 if right else 1),
                      "PI/5" if right else "0"))
        chord = "+".join(f"{amp}*sin(2*PI*{freq}*t+{phase})" for amp, freq, phase in tones)
        expr = f"({chord})*(0.72+0.28*sin(2*PI*{profile['mod']}*t))"
        if profile["beat"]:
            expr += f"+{profile['beat_amp']*(.9 if right else 1)}*max(0,sin(2*PI*{profile['beat']}*t))^2"
        channels.append(expr)
    fade = min(3, duration_s / 2)
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"aevalsrc='{'|'.join(channels)}':s={sr}:d={duration_s}", "-af",
                    f"acompressor=threshold=0.04:ratio=2:attack=12:release=160,afade=in:d={fade},"
                    f"afade=out:st={duration_s-fade}:d={fade}", "-b:a", "192k", str(out_path)],
                   check=True, timeout=240)
    logger.info(f"Generated ambient music: {duration_s:.0f}s ({mood})")


# ── color themes ─────────────────────────────────────────────

def dialogue_mix(narration, duration, mood, run_id, cues=None, accents=()):
    """Mix the same recorded voice and mood score on either route."""
    window = RouteWindow("score", ["ducked_music", "quiet_music"])
    bed = TEMP_DIR / f"{run_id}_bed.mp3"
    mix = TEMP_DIR / f"{run_id}_dialogue.m4a"
    try:
        if cues:
            with tempfile.TemporaryDirectory(dir=TEMP_DIR) as work:
                root = Path(work)
                names = []
                for i, (seconds, color) in enumerate(cues):
                    piece = root / f"cue-{i}.mp3"
                    if color == "silence":
                        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "anullsrc=r=22050:cl=stereo", "-t", str(seconds), str(piece)], check=True, timeout=120)
                    else:
                        _generate_ambient_music(seconds, piece, color)
                    names.append(f"file '{piece.name}'\nduration {seconds:.6f}\n")
                (root / "score.txt").write_text("".join(names))
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "1",
                    "-i", "score.txt", "-ar", "48000", "-ac", "2", str(bed.resolve())], cwd=root, check=True, timeout=240)
        else:
            _generate_ambient_music(duration, bed, mood=mood)
        # Quiet, original diegetic accents only for corresponding shot directions.
        # Mix into the bed before ducking, never into the dialogue bus.
        if accents:
            tones = [f"0.025*sin(2*PI*{freq}*(t-{at:.3f}))*exp(-14*max(0,t-{at:.3f}))*"
                     f"between(t,{at:.3f},{at+.3:.3f})" for at, freq in accents if math.isfinite(at)]
            with tempfile.TemporaryDirectory(dir=TEMP_DIR) as work:
                scored = Path(work) / "accented.mp3"
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(bed), "-f", "lavfi", "-i",
                    f"aevalsrc='{'+'.join(tones)}':s=48000:d={duration}", "-filter_complex",
                    "[0:a][1:a]amix=inputs=2:duration=first:normalize=0", "-b:a", "192k", str(scored)],
                    check=True, timeout=300)
                scored.replace(bed)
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
                    "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k", str(mix),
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
            if os.getenv("STUDIO_MODE") == "local" and duration >= 3 and sc.get("beat") == "surprise":
                # Give the reveal a breath without moving the narration or picture.
                cues.append((.45, "silence"))
                duration -= .45
            if cues and cues[-1][1] == mood:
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
        theme = random.choice(_THEMES)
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
            for chapter, sa in enumerate(sentence_audios):
                pages = []
                end = cursor
                for i, (text, duration) in enumerate(caption_pages(sa)):
                    start = round(end * self.fps)
                    end += duration
                    name = f"page-{chapter}-{i}.png"
                    self._make_subtitle_overlay(replace(sa, sentence=text), theme).save(root / name)
                    pages.append((start, round(end * self.fps), name))
                for idx, duration in sa.visual_shots:
                    first = round(cursor * self.fps)
                    cursor += duration
                    last = round(cursor * self.fps)
                    if last <= first:
                        continue
                    listing = []
                    for begin, finish, name in pages:
                        frames = min(last, finish) - max(first, begin)
                        if frames > 0:
                            listing.extend([f"file '{name}'", f"option framerate {self.fps}",
                                            f"duration {frames / self.fps:.9f}"])
                    (root / "captions.txt").write_text("\n".join(listing) + "\n")
                    target = f"shot-{len(segments)}.mp4"
                    logger.info("Rendering %s: %d frames", target, last - first)
                    filters = (f"[0:v]fps={self.fps},scale={self.w}:{self.h}:force_original_aspect_ratio=increase,"
                               f"crop={self.w}:{self.h},setsar=1,eq=brightness=-0.04[bg];[bg][1:v]overlay")
                    window = RouteWindow("encoder", ["normal", "low_resource"])
                    for profile in window.routes:
                        threads = "2" if profile == "normal" else "1"
                        try:
                            encode(["-stream_loop", "-1", "-threads", threads, "-i", str(Path(scene_videos[idx]).resolve()),
                                    "-f", "concat", "-safe", "0", "-i", "captions.txt", "-filter_complex", filters,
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
        if len(lines) > 2 or any(f_sub.getlength(line) > self.w - 180 for line in lines):
            raise ValueError("Spoken caption exceeds documentary safe area")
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
