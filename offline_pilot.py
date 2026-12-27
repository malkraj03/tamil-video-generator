"""Watermarked local storyboard, never a release asset or proof of speech."""
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features
from pydub import AudioSegment

import first_season
import pilot_motion

ROOT = Path(__file__).resolve().parent
FPS = 12
SIZE = (540, 960)


def voice():
    if sys.platform == "darwin" and shutil.which("say"):
        available = subprocess.check_output(["say", "-v", "?"], text=True, timeout=10)
        if re.search(r"^Vani\s+ta_IN\b", available, re.MULTILINE):
            return "Vani"
    if shutil.which("espeak-ng"):
        return "espeak-ng"
    raise RuntimeError("Install the macOS Vani Tamil voice or espeak-ng with Tamil support")


def speak(text, speaker, folder):
    path = folder / ("line.aiff" if speaker == "Vani" else "line.wav")
    command = (["say", "-v", "Vani", "-o", str(path), text] if speaker == "Vani" else
               ["espeak-ng", "-v", "ta", "-s", "145", "-w", str(path), text])
    subprocess.run(command, check=True, timeout=30)
    with path.open("rb") as stream:
        clip = AudioSegment.from_file(stream).set_channels(1).set_frame_rate(24000)
    if not clip.rms or not 200 <= len(clip) <= 30000:
        raise ValueError("Local narrator returned unusable audio")
    return clip + AudioSegment.silent(duration=230, frame_rate=24000)


def caption(draw, text, font):
    lines = [""]
    for word in text.split():
        line = (lines[-1] + " " + word).strip()
        if font.getlength(word) > 492:
            raise ValueError("Caption word exceeds frame width")
        if font.getlength(line) > 492:
            lines.append(word)
        else:
            lines[-1] = line
    top = 887 - 40 * len(lines)
    draw.rounded_rectangle((10, top-15, 530, 899), 16, fill="#08181e")
    for i, line in enumerate(lines):
        draw.text((270, top + i*40), line, font=font, fill="#fff4d8", anchor="mt")


def render():
    if not features.check_feature("raqm"):
        raise RuntimeError("Pillow with RAQM is required to shape Tamil captions")
    speaker = voice()
    font = ImageFont.truetype(str(ROOT / "assets/fonts/NotoSansTamil.ttf"), 24)
    label = ImageFont.load_default(size=18)
    output = ROOT / "temp" / "offline-preview"
    output.mkdir(parents=True, exist_ok=True)
    scenes = first_season.pilot()["scenes"]
    with tempfile.TemporaryDirectory(dir=output) as directory:
        folder = Path(directory)
        track = AudioSegment.empty()
        timeline = []
        for shot, scene in zip(pilot_motion.SHOTS, scenes, strict=True):
            start = len(track)
            for line in re.split(r"(?<=[.?!])\s+|(?<=’)\s+", scene["narration"]):
                track += speak(line, speaker, folder)
                timeline.append((shot, start, len(track), line))
        with (folder / "voice.wav").open("wb") as stream:
            track.export(stream, format="wav")
        draft = folder / "pilot.mp4"
        command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                   "-s", "540x960", "-r", str(FPS), "-i", "-", "-i", str(folder / "voice.wav"),
                   "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                   "-movflags", "+faststart", str(draft)]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as proc:
            n = 0
            for shot, start, end, line in timeline:
                while n < math.ceil(end * FPS / 1000):
                    frame = pilot_motion.frame(shot, n / FPS - start / 1000).resize(SIZE, Image.Resampling.LANCZOS)
                    draw = ImageDraw.Draw(frame)
                    draw.rectangle((0, 0, 540, 50), fill="#08181e")
                    draw.text((270, 25), "OFFLINE PREVIEW  /  NOT FOR PUBLICATION",
                              fill="#fab657", font=label, anchor="mm")
                    caption(draw, line, font)
                    proc.stdin.write(frame.tobytes())
                    n += 1
        if proc.returncode:
            raise RuntimeError("Preview encoding failed")
        target = output / "third-bell-preview.mp4"
        draft.replace(target)
        print(f"Preview only: {target} ({speaker}, {len(track)/1000:.1f}s)")


if __name__ == "__main__":
    render()
