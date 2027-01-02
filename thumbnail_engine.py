"""Subject-first Tamil covers from licensed scene images or the finished reel."""
import subprocess
from io import BytesIO

from PIL import Image, ImageDraw, ImageEnhance, ImageOps, ImageStat

from config import CHANNEL_NAME, THUMBNAIL_DIR
from video_engine import _find_font, _wrap

CREAM = "#fff2d1"
GOLD = "#ffbf57"
INK = "#132d30"


def _cover(photo, headline, size, label):
    w, h = size
    portrait = h > w
    canvas = Image.new("RGB", size, INK)
    art_box = (0, int(.25*h), w, int(.60*h)) if portrait else (int(.49*w), 0, w, h)
    aw, ah = art_box[2]-art_box[0], art_box[3]-art_box[1]
    art = ImageOps.fit(photo.convert("RGB"), (aw, ah), Image.Resampling.LANCZOS)
    canvas.paste(ImageEnhance.Contrast(art).enhance(1.08), art_box[:2])
    d = ImageDraw.Draw(canvas)
    margin = int(.058*w)
    d.rectangle((margin, int(h*(.207 if portrait else .13)), margin+int(w*.055),
                 int(h*(.207 if portrait else .13))+5), fill=GOLD)
    d.text((margin+int(w*.075), int(h*(.207 if portrait else .13))),
           label, anchor="lm", fill=CREAM, font=_find_font(int(w*.022)))
    area = int(w*(.88 if portrait else .395))
    height = int(h*(.18 if portrait else .54))
    headline = " ".join(headline.split()) or CHANNEL_NAME
    for pts in range(int(w*(.14 if portrait else .085)), 15, -2):
        font = _find_font(pts)
        lines = _wrap(headline, font, area)
        # Tamil marks extend beyond Latin caps. Measure ink, not nominal font size.
        bounds = [d.textbbox((0, 0), line, font=font, stroke_width=1) for line in lines]
        gap = int(pts*.21)
        block = sum(b[3]-b[1] for b in bounds)+gap*(len(lines)-1)
        if block <= height and all(b[2]-b[0] <= area for b in bounds):
            break
    y = int(.625*h) if portrait else int(.48*h-block/2)
    for i, (line, b) in enumerate(zip(lines, bounds)):
        color = GOLD if i == len(lines)-1 else CREAM
        d.text((margin-b[0], y-b[1]), line, font=font, fill=color, stroke_width=1, stroke_fill=color)
        y += b[3]-b[1]+gap
    if portrait:
        d.rectangle((0, art_box[3]-4, w, art_box[3]), fill=GOLD)
    else:
        d.rectangle((art_box[0]-5, 0, art_box[0], h), fill=GOLD)
    return canvas


def _save(image, path):
    for quality in (93, 85, 74):
        image.save(path, "JPEG", quality=quality, optimize=True)
        if path.stat().st_size < 2_000_000:
            return path
    raise ValueError("Cover exceeds 2 MB")


def generate_thumbnail(text, scene_images, run_id):
    best, score = None, -1
    for path in scene_images:
        try:
            with Image.open(path) as source:
                thumb = source.convert("L").resize((96, 54))
                stats = ImageStat.Stat(thumb)
                rank = stats.stddev[0] - abs(stats.mean[0]-128)*.3
                if rank > score or best is None:
                    best, score = source.convert("RGB"), rank
        except OSError:
            continue
    if best is None:
        raise ValueError("No decodable scene for thumbnail")
    return _save(_cover(best, text, (1280,720), CHANNEL_NAME.upper()[:28]),
                 THUMBNAIL_DIR / f"thumb_{run_id}.jpg")


def portrait_cover(photo, headline):
    """Full-bleed poster; keep the question inside a centred square crop."""
    image = ImageOps.fit(photo.convert("RGB"), (1080, 1920), Image.Resampling.LANCZOS)
    fade = Image.new("L", (1, 1920))
    fade.putdata([round(255*min(1, max(0, (y-750)/425))) for y in range(1920)])
    image.paste((4, 14, 28), (0, 0, 1080, 1920), fade.resize(image.size))
    draw = ImageDraw.Draw(image)
    for size in range(142, 30, -3):
        font = _find_font(size)
        font.set_variation_by_axes([850, 90])
        lines = _wrap(headline, font, 925)
        boxes = [draw.textbbox((0, 0), line, font=font) for line in lines]
        height = sum(b[3]-b[1] for b in boxes) + 28*(len(lines)-1)
        if height < 354 and all(b[2]-b[0] < 945 for b in boxes):
            break
    else:
        raise ValueError("Headline too long for a mobile cover")
    y = 1210-height//2
    for j, (line, b) in enumerate(zip(lines, boxes)):
        x = (1080-b[2]-b[0])//2
        draw.text((x,y-b[1]),line,font=font,fill=GOLD if j==len(lines)-1 else CREAM,
                  stroke_width=3,stroke_fill="#03111f")
        y += b[3]-b[1]+28
    return image


def video_covers(video, headline, destination, label="TAMIL STORIES", at=None, landscape=None):
    if at is None:
        duration = float(subprocess.check_output(
            ["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(video)],
            text=True,timeout=20))
        times = [duration*f for f in (.03,.12,.23,.34,.46,.57)]
    else:
        times = [at]
    best, score = None, float("-inf")
    for second in times:
        frame = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", str(second), "-i", str(video),
                                "-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-"],
                               capture_output=True, check=True, timeout=45).stdout
        if not frame:
            continue
        with Image.open(BytesIO(frame)) as src:
            centre = src.crop((0, int(src.height*.22), src.width, int(src.height*.59)))
            stats = ImageStat.Stat(centre.convert("L").resize((108,126)))
            rank = stats.stddev[0] - abs(stats.mean[0]-120)*.22
            if rank > score:
                score, best = rank, src.convert("RGB")
    if best is None:
        raise ValueError("No decodable frame for cover")
    photo = best.crop((0, int(best.height*.30), best.width, int(best.height*.71)))
    if at is None and not landscape:
        return _save(portrait_cover(best, headline), destination)
    _save(_cover(photo, headline, (1080,1920), label), destination)
    if landscape:
        _save(_cover(photo, headline, (1280,720), label), landscape)


def attach_cover(video, cover, output):
    """Append a selectable poster without delaying the opening hook or subtitles."""
    duration = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration",
         "-of", "csv=p=0", str(video)], text=True, timeout=20).strip())
    if duration + .6 > 180:
        raise ValueError("Cover tail would exceed the vertical duration limit")
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video), "-i", str(cover),
        "-filter_complex", f"[0:v]tpad=stop_mode=clone:stop_duration=0.6[v];"
        f"[v][1:v]overlay=enable='gte(t,{duration})'[out];[0:a]apad[a]",
        "-map", "[out]", "-map", "[a]", "-t", f"{duration+.6:.6f}", "-c:v", "libx264",
        "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", str(output),
    ], check=True, timeout=900)
    return round((duration + .3) * 1000)
