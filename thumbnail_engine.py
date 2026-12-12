"""
Thumbnail Engine - generates a professional YouTube thumbnail (1280x720).

Design:
  - Uses the best scene image as background
  - Darkened / colour-graded for contrast
  - Large, bold text overlay (2-4 words)
  - Accent colour border / glow
"""

import logging
import os
import random
from pathlib import Path
from typing import List, Optional

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from config import FONT_PATHS, THUMB_HEIGHT, THUMB_WIDTH, THUMBNAIL_DIR, CHANNEL_NAME

logger = logging.getLogger(__name__)


def _font(size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_PATHS:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap(text: str, font, max_w: int) -> List[str]:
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


_ACCENT_COLORS = [
    (255, 215, 0),   # gold
    (0, 200, 255),   # cyan
    (255, 80, 80),   # red
    (100, 255, 100), # green
    (255, 150, 50),  # orange
]


def generate_thumbnail(
    text: str,
    scene_images: List[Path],
    run_id: str,
) -> Path:
    """
    Create a 1280x720 YouTube thumbnail.

    Args:
        text: 2-5 words to display prominently.
        scene_images: available scene images (picks the best one).
        run_id: unique identifier.

    Returns:
        Path to saved thumbnail JPEG.
    """
    w, h = THUMB_WIDTH, THUMB_HEIGHT
    accent = random.choice(_ACCENT_COLORS)

    # Pick a background image (prefer middle scenes for visual interest)
    bg = None
    if scene_images:
        mid = len(scene_images) // 2
        candidates = scene_images[max(0, mid - 1):mid + 2]
        for bp in candidates:
            try:
                bg = Image.open(bp).convert("RGB")
                break
            except Exception:
                continue

    if bg is None:
        bg = Image.new("RGB", (w, h), (20, 20, 60))

    bg = _fit_cover(bg, w, h)
    bg = ImageEnhance.Brightness(bg).enhance(0.56)
    bg = ImageEnhance.Contrast(bg).enhance(1.35)
    bg = ImageEnhance.Color(bg).enhance(1.10)
    bg = bg.filter(ImageFilter.GaussianBlur(radius=1.6))

    bg = bg.convert("RGBA")
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    fade_w = int(w * 0.70)
    for x in range(fade_w):
        alpha = int(225 * (1 - x / fade_w) ** 1.35)
        odraw.line([(x, 0), (x, h)], fill=(0, 0, 0, alpha))
    odraw.ellipse([(int(w * 0.55), 30), (w + 140, h - 20)], fill=accent + (34,))
    odraw.rounded_rectangle([(18, 18), (w - 18, h - 18)], radius=26, outline=accent + (255,), width=7)
    bg = Image.alpha_composite(bg, overlay)
    draw = ImageDraw.Draw(bg)

    badge_text = CHANNEL_NAME.upper()[:26]
    f_badge = _font(28)
    bb = draw.textbbox((0, 0), badge_text, font=f_badge)
    badge_w = bb[2] - bb[0]
    draw.rounded_rectangle([(44, 36), (44 + badge_w + 44, 92)], radius=16, fill=(0, 0, 0, 170))
    draw.text((66, 49), badge_text, fill=accent + (255,), font=f_badge)

    font_size = 118
    f = _font(font_size)
    lines = _wrap(text, f, int(w * 0.55))
    if len(lines) > 3:
        font_size = 92
        f = _font(font_size)
        lines = _wrap(text, f, int(w * 0.55))
    if len(lines) > 4:
        font_size = 76
        f = _font(font_size)
        lines = _wrap(text, f, int(w * 0.55))

    line_h = int(font_size * 1.10)
    total_h = len(lines) * line_h
    text_x = 68
    y_start = max(130, (h - total_h) // 2)

    bar_pad = 28
    bar_x0, bar_x1 = 44, int(w * 0.66)
    bar_y0 = y_start - bar_pad
    bar_y1 = y_start + total_h + bar_pad
    draw.rounded_rectangle(
        [(bar_x0 + 10, bar_y0 + 14), (bar_x1 + 10, bar_y1 + 14)],
        radius=24, fill=(0, 0, 0, 95),
    )
    draw.rounded_rectangle(
        [(bar_x0, bar_y0), (bar_x1, bar_y1)],
        radius=24, fill=(0, 0, 0, 188), outline=accent + (190,), width=3,
    )
    draw.rectangle([(bar_x0, bar_y0), (bar_x0 + 14, bar_y1)], fill=accent + (255,))

    for i, ln in enumerate(lines):
        y = y_start + i * line_h
        draw.text(
            (text_x, y), ln,
            fill=(255, 255, 255, 255),
            font=f,
            stroke_width=8,
            stroke_fill=(0, 0, 0, 235),
        )

    f_sm = _font(30)
    handle = f"{CHANNEL_NAME}  |  WATCH NOW"
    draw.text((46, h - 64), handle, fill=(255, 255, 255, 220), font=f_sm)

    out_path = THUMBNAIL_DIR / f"thumb_{run_id}.jpg"
    bg.convert("RGB").save(str(out_path), "JPEG", quality=95)
    logger.info(f"Thumbnail saved: {out_path}")
    return out_path


def _fit_cover(img: Image.Image, tw: int, th: int) -> Image.Image:
    iw, ih = img.size
    scale = max(tw / iw, th / ih)
    nw, nh = int(iw * scale), int(ih * scale)
    img = img.resize((nw, nh), Image.LANCZOS)
    left = (nw - tw) // 2
    top = (nh - th) // 2
    return img.crop((left, top, left + tw, top + th))
