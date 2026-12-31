"""Render the Tamil mystery preview offline or with an opt-in Edge neural dub."""

import argparse
import asyncio
import hashlib
import io
import math
import re
import subprocess
import tempfile
from pathlib import Path

import edge_tts
import numpy as np
import skia as sk
from PIL import Image, ImageDraw, ImageFont, features
from pydub import AudioSegment
from pydub.silence import detect_leading_silence

import first_season
from film_art import INK, SHOTS, Art, compose, ease
from offline_pilot import ROOT, speak, voice

FPS = 24
WIDTH, HEIGHT = 1080, 1920


def subtitles(text, shot):
    image = Image.new("RGBA", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(ROOT / "assets/fonts/NotoSansTamil.ttf"), 50)
    lines = [""]
    for word in text.split():
        line = (lines[-1] + " " + word).strip()
        if font.getlength(line) > 940:
            lines.append(word)
        else:
            lines[-1] = line
    for i, line in enumerate(lines):
        draw.text(
            (540, 1580 - 80 * (len(lines) - 1 - i)),
            line,
            anchor="mm",
            font=font,
            fill="#fff2d0",
            stroke_width=4,
            stroke_fill="#0b091a",
        )
    draw.rounded_rectangle((54, 71, 314, 123), radius=26, fill="#0b091ab9")
    draw.ellipse((77, 91, 90, 104), fill="#ffb245")
    draw.text(
        (105, 97), "PILOT   /   PREVIEW", font=ImageFont.load_default(size=21), anchor="lm", fill="#ffe0a1"
    )
    if shot == "ring":
        draw.text(
            (540, 1320),
            first_season.TITLE,
            anchor="mm",
            font=ImageFont.truetype(str(ROOT / "assets/fonts/NotoSansTamil.ttf"), 96),
            fill="#ffd376",
            stroke_width=5,
            stroke_fill="#140b20",
        )
    return sk.Image.fromarray(np.asarray(image), colorType=sk.ColorType.kRGBA_8888_ColorType)


# Rate %, pitch offset in Hz, relative level in dB, pause after the phrase in ms.
# Split at word boundaries only; the Tamil script remains the sole source of dialogue.
DIRECTION = {
    "ring": [(0, 6, 1, 100)],
    "blackout": [(8, 1, 0, 120)],
    "echo": [(-5, -6, -1, 320)],
    "ravi": [(0, -5, -1, 160)],
    "memory": [(-10, -8, -2, 410)],
    "question": [(5, 15, 1, 240), (-3, 11, 0, 430)],
    "silence": [(-12, -9, -2, 380)],
    "answer": [(3, -3, -1, 220), (-3, -4, 0, 180)],
    "watch": [(-5, -7, -1, 230)],
    "third": [(-9, -7, 1, 90)],
    "down": [(6, 0, 0, 110)],
    "spill": [(7, 2, 0, 120)],
    "cord": [(-5, -6, -1, 290)],
    "realize": [(5, 4, -1, 190)],
    "who": [(-8, 1, -2, 230), (3, 14, 1, 350)],
    "grille": [(7, 0, 0, 100)],
    "tug": [(13, 8, 1, 70)],
    "resist": [(8, 4, 1, 100)],
    "knot": [(1, -3, 0, 180)],
    "eyes": [(-5, -7, -1, 490)],
    "warning": [(6, 7, 1, 340), (-12, -9, -1, 240)],
}


async def neural_take(text, speaker, rate, pitch, cache):
    """Cache decoded-and-checked preview speech independently from the mix."""
    key = hashlib.sha256(repr((speaker, rate, pitch, text)).encode()).hexdigest()
    path = cache / f"{key}.mp3"
    if path.exists():
        raw = path.read_bytes()
    else:
        stream = edge_tts.Communicate(text, speaker, rate=rate, pitch=pitch)
        raw = b"".join([item["data"] async for item in stream.stream() if item["type"] == "audio"])
    take = AudioSegment.from_file(io.BytesIO(raw), format="mp3").set_frame_rate(24000).set_channels(1)
    left = max(0, detect_leading_silence(take, -48) - 50)
    right = max(0, detect_leading_silence(take.reverse(), -48) - 75)
    take = take[left : len(take) - right]
    if not take.rms or len(take) < 300:
        raise ValueError("Invalid neural preview speech")
    if not path.exists():
        path.write_bytes(raw)
    return take


async def dub(shot, line, cache, directed=False):
    """Keep dialogue attribution with the narrator, not the character."""
    takes = [("narrator", line)]
    if shot == "answer":
        intro, quote = line.split("‘", 1)
        takes = [("narrator", intro.rstrip(", ") + "."), ("ravi", quote)]
    elif shot == "warning":
        takes = [("ravi", line)]
    elif shot in ("question", "realize", "who"):
        takes = [("meena", line)]
    if directed and shot in ("question", "who", "warning"):
        role, text = takes[0]
        call, rest = text.split(maxsplit=1)
        takes = [(role, call.rstrip(",") + ("!" if shot == "warning" else ".")), (role, rest)]
    clip = AudioSegment.silent(duration=60, frame_rate=24000)
    for i, (role, text) in enumerate(takes):
        speaker, rate, pitch = {
            "meena": ("ta-IN-PallaviNeural", "+2%", "+8Hz"),
            "ravi": ("ta-IN-ValluvarNeural", "-7%", "-5Hz"),
            "narrator": ("ta-IN-PallaviNeural", "+3%", "-3Hz"),
        }[role]
        level = 0
        pause = 240 if shot in ("who", "silence", "memory") else 140
        if directed and shot in DIRECTION:
            speed, offset, level, pause = DIRECTION[shot][i]
            rate, pitch = f"{speed:+d}%", f"{offset:+d}Hz"
        take = await neural_take(text.strip("‘’ "), speaker, rate, pitch, cache)
        take = take.apply_gain(min(-18 + level - take.dBFS, -2 - take.max_dBFS))
        clip += take.fade_in(8).fade_out(20)
        clip += AudioSegment.silent(duration=pause, frame_rate=24000)
    return clip


def score(voice_track, timeline, directed=False):
    """A low string pulse, filtered rain and event-synchronous brass chimes."""
    sr = 24000
    audio = voice_track.set_channels(1).set_sample_width(2).set_frame_rate(sr)
    speech = np.asarray(audio.get_array_of_samples(), dtype=float) / 32768
    rng = np.random.default_rng(262)
    mix = rng.normal(0, 0.002, len(speech))

    def note(start, seconds, hz, volume, decay, attack=0.01):
        dest = mix[int(start * sr) : int((start + seconds) * sr)]
        x = np.arange(len(dest)) / sr
        dest += (
            volume
            * np.sin(2 * np.pi * hz * x)
            * np.exp(-decay * x)
            * np.minimum(x / attack, 1)
            * np.minimum((seconds - x) * 6, 1)
        )

    for i in range(math.ceil(len(audio) / 600)):
        t = i * 0.6
        root = (110, 87.31, 98, 82.41)[(i // 8) % 4]
        if not i % 4:
            for f in (root, 1.5 * root, 2.003 * root):
                note(t, 3.8, f, 0.018, 0.48, 0.48)
        note(t, 1.4, root * (2, 3, 4, 3)[i % 4], 0.016, 3.8)
    for shot, start, end, _ in timeline:
        if shot in ("ring", "echo", "third"):
            for ratio, vol in ((1, 0.092), (2.01, 0.041), (2.72, 0.023), (4.16, 0.017), (6.1, 0.008)):
                note(start, 4.8, 440 * ratio, vol, 0.75 + ratio * 0.19)
        if shot in ("blackout", "grille", "tug", "knot", "warning"):
            for f in (55, 82.4, 111):
                note(start, 1.8, f, 0.061, 3.2)
        if shot == "watch":
            for t in np.arange(start, end, 0.5):
                note(t, 0.1, 1650, 0.087, 65, 0.002)
    if directed:
        times = {shot: start for shot, start, _, _ in timeline}
        # Leave the unanswered question hanging. Pull the score out before Ravi speaks.
        x = np.arange(len(mix)) / sr
        mix *= np.interp(
            x,
            [
                times["silence"] - 0.4,
                times["silence"],
                times["answer"],
                times["answer"] + 0.6,
                times["eyes"],
                times["warning"] - 0.35,
            ],
            [1, 0.09, 0.09, 1, 0.85, 0.025],
        )
        for beat in np.arange(times["tug"], times["eyes"], 0.76):
            note(beat, 0.35, 72, 0.065, 12)
            note(beat + 0.16, 0.28, 92, 0.038, 14)
    mix *= np.minimum(np.arange(len(mix))[::-1] / sr, 1)
    # Anticipate dialogue by 80 ms and release slowly so the bed doesn't pump between syllables.
    blocks = np.pad(speech, (0, -len(speech) % 480)).reshape(-1, 480)
    level = np.sqrt(np.mean(blocks**2, axis=1))
    active = np.maximum.reduce([np.pad(level, (0, 4))[i : i + len(level)] for i in range(5)])
    gain = 0.62 - 0.44 * np.clip(active / 0.035, 0, 1)
    for i in range(1, len(gain)):
        gain[i] = min(gain[i], gain[i - 1] + 0.018)
    mix *= np.interp(np.arange(len(mix)), np.arange(len(gain)) * 480, gain)
    pcm = (np.clip(speech + mix, -0.89, 0.89) * 32767).astype("<i2")
    return AudioSegment(pcm.tobytes(), sample_width=2, frame_rate=sr, channels=1)


def render(neural=False, directed=False, *, preview=None, narrator=None):
    if not features.check_feature("raqm"):
        raise RuntimeError("Tamil caption rendering requires Pillow with RAQM")
    neural = neural or directed
    if preview and (neural or directed):
        raise ValueError("Qualification preview must use offline audio")
    speaker = None if neural or narrator else voice()
    output = preview or ROOT / "temp/offline-preview"
    fps = 30 if preview else FPS
    output.mkdir(parents=True, exist_ok=True)
    cache = output / "preview-voices"
    if neural:
        cache.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as directory:
        folder = Path(directory)
        track = AudioSegment.silent(duration=180, frame_rate=24000)
        timeline = []
        for shots, scene in zip(SHOTS, first_season.pilot()["scenes"], strict=True):
            lines = re.split(r"(?<=[.?!])\s+|(?<=’)\s+", scene["narration"])
            for shot, line in zip(shots, lines, strict=True):
                start = len(track) / 1000
                if narrator:
                    track += narrator(line)
                elif neural:
                    track += asyncio.run(dub(shot, line, cache, directed))
                else:
                    track += speak(line, speaker, folder)
                if shot in ("ring", "third", "warning"):
                    track += AudioSegment.silent(duration=650, frame_rate=24000)
                timeline.append((shot, start, len(track) / 1000, line))
        with (folder / "mix.wav").open("wb") as stream:
            score(track, timeline, directed or bool(preview)).export(stream, format="wav")
        draft = folder / "film.mp4"
        surface = sk.Surface(WIDTH, HEIGHT)
        fmt = {sk.ColorType.kRGBA_8888_ColorType: "rgba", sk.ColorType.kBGRA_8888_ColorType: "bgra"}[
            surface.makeImageSnapshot().colorType()
        ]
        cmd = [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            fmt,
            "-s",
            "1080x1920",
            "-r",
            str(fps),
            "-i",
            "-",
            "-i",
            str(folder / "mix.wav"),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "17",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-af",
            "pan=stereo|c0=c0|c1=c0,loudnorm=I=-15:TP=-2:LRA=8" if preview else "loudnorm=I=-16:TP=-2:LRA=8",
            "-ar",
            "48000",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            str(draft),
        ]
        canvas = surface.getCanvas()
        art = Art(canvas)
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
            n = 0
            for shot, start, end, line in timeline:
                print(shot, round(start, 2), round(end, 2), flush=True)
                overlay = subtitles(line, shot)
                while n < math.ceil(end * fps):
                    t = max(0, n / fps - start)
                    with art.at(0, 0, 2):
                        ms = round(1000 * n / fps)
                        speaking = min(1, track[ms : ms + 60].rms / 2800)
                        compose(art, shot, t, t / (end - start), n / fps, speaking)
                        if shot in ("balcony", "watch", "spill", "grille", "eyes") and t < 0.29:
                            x = 940 * ease(t / 0.29) - 200
                            art.path("190d25", (x, -1), (x + 120, -1), (x - 65, 963), (x - 185, 963))
                            art.path("ffb145", (x + 120, -1), (x - 65, 963), w=4)
                    canvas.drawImage(overlay, 0, 0)
                    if end == timeline[-1][2]:
                        canvas.drawPaint(art.paint(INK, alpha=1 - ease((end - n / fps) * 1.75)))
                    proc.stdin.write(surface.makeImageSnapshot().tobytes())
                    n += 1
        if proc.returncode:
            raise RuntimeError("Animation encoding failed")
        target = output / ("third-bell-neural.mp4" if neural else "third-bell-motion.mp4")
        if directed:
            target = output / "third-bell-dramatic.mp4"
        draft.replace(target)
        print(target)
        return target, timeline


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--neural", action="store_true", help="Send pilot dialogue to Microsoft Edge TTS")
    parser.add_argument(
        "--dramatic", action="store_true", help="Use scene-directed Edge Tamil voices and score"
    )
    args = parser.parse_args()
    render(args.neural, args.dramatic)
