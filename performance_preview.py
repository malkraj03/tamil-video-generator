"""Redub watermarked review cuts only. Never generate release speech or approval."""

import argparse
import asyncio
import re
import shutil
import subprocess

import numpy as np
from pydub import AudioSegment

from film_art import SHOTS
from motion_preview import ROOT, neural_take, score
from speech_verification import tokens

OUT = ROOT / "temp/offline-preview"
SR = 24000
PALLAVI = "ta-IN-PallaviNeural"
VALLUVAR = "ta-IN-ValluvarNeural"
ANBU = "ta-SG-AnbuNeural"

# Each cue is one thought. Keep the questioner's voice distinct from the guide.
# Delivery: rate %, pitch offset Hz, relative level dB, pause after (ms).
SCIENCE = [
    (8, 7, 1, 135),
    (7, 5, 0, 115),
    (1, 3, 0, 155),
    (4, 1, -1, 210),
    (5, 4, 0, 145),
    (9, 6, 1, 130),
    (5, 0, 0, 90),
    (0, -2, -1, 125),
    (6, -1, 0, 100),
    (1, 5, 0, 200),
    (7, 3, 1, 265),
    (3, -3, 0, 230),
    (6, 5, 1, 260),
    (0, -4, -1, 55),
    (1, -2, 0, 230),
    (4, 4, 0, 50),
    (0, 2, 1, 185),
]
STORY = [
    (-3, -3, -1, 590),
    (10, -4, 0, 110),
    (-3, -8, -2, 415),
    (2, -5, -1, 245),
    (4, -3, -1, 120),
    (-11, -9, -3, 430),
    (6, 9, 0, 290),
    (-10, -10, -3, 320),
    (4, -5, -1, 170),
    (0, -6, -2, 275),
    (-7, -8, 0, 605),
    (8, 0, 0, 90),
    (9, 2, 0, 105),
    (-4, -7, -2, 235),
    (7, 6, 0, 130),
    (5, 11, 1, 290),
    (8, -3, -1, 110),
    (13, 7, 2, 150),
    (10, 1, 1, 130),
    (-1, -6, -1, 200),
    (-4, -9, -3, 550),
    (-10, -7, -1, 365),
]


def direction(story, i, text):
    rate, pitch, level, tail = (STORY if story else SCIENCE)[i - 1]
    text = text.strip("‘’ ")
    voice = PALLAVI if story or i not in (1, 5, 11) else VALLUVAR
    if story and i in (7, 9, 22):
        first, rest = text.split("‘" if i == 9 else " ", 1)
        if i == 9:
            return [(PALLAVI, first.rstrip(", ") + ".", 7, -4, -2, 185), (VALLUVAR, rest, -5, -6, 0, tail)]
        if i == 7:
            return [(PALLAVI, first.rstrip(",") + "?", -5, 12, -2, 300), (PALLAVI, rest, 6, 7, -1, tail)]
        return [(VALLUVAR, first.rstrip(",") + "!", 9, 8, 2, 380), (VALLUVAR, rest, rate, pitch, level, tail)]
    if story and i == 16:
        first, rest = text.split(" ", 1)
        return [(PALLAVI, first + "…", -6, 3, -2, 220), (PALLAVI, rest, 2, 12, 1, tail)]
    if not story and i in (4, 11, 13, 16):
        first, rest = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)
        return [
            (voice, first, rate + 3, pitch, level, 165 if i != 13 else 280),
            (voice, rest, rate - 2, pitch + (5 if i in (11, 13) else -4), level - 1, tail),
        ]
    return [(voice, text, rate, pitch, level, tail)]


def male_direction(story, i, text, speaker):
    """One storyteller voices the entire passage, including quoted lines."""
    parts = direction(story, i, text)
    if story and i == 22:
        # A sharp call, then a deliberate warning. Never detach the negation.
        name, warning = text.strip("‘’ ").split(" ", 1)
        return [(speaker, name.rstrip(",") + "!", 4, 10, 2, 450), (speaker, warning, -9, -9, -1, 160)]
    if story and i in (3, 21):
        # Delay the reveal without changing the words.
        word = {3: "மீண்டும்", 21: "முறையாக"}[i]
        text = text.replace(word + " ", word + ", ", 1)
        parts = [(speaker, text, STORY[i - 1][0] + 6, STORY[i - 1][1], STORY[i - 1][2], 170)]
    directed = []
    for j, (_, line, rate, pitch, level, pause) in enumerate(parts):
        if story and i == 9 and j == 1:
            rate, pitch, level = -6, -10, -1
        elif story and i in (7, 15, 16):
            pitch = min(8, pitch)
        elif not story:
            pitch = 7 if line.endswith("?") else pitch - 2
        elif i not in (18, 19):
            pitch = max(-7, pitch - 2)
        directed.append((speaker, line, rate, pitch, level, pause))
    return directed


def inflect(take, text, quiet):
    """Subtle within-phrase accents; preserve duration and both endpoints."""
    pcm = np.asarray(take.get_array_of_samples(), dtype=float)
    if len(pcm) < SR * 0.45:
        return take
    t = np.linspace(0, 1, len(pcm))
    question = text.endswith("?")
    knots = [0, 0.18, 0.46, 0.68, 0.88, 1]
    shape = [0, 0.01, -0.012, -0.02, 0.038, 0.023] if question else [0, 0.018, 0.007, -0.003, -0.022, -0.025]
    speed = 1 + np.interp(t, knots, shape)
    cursor = np.cumsum(speed) - speed[0]
    cursor *= (len(pcm) - 1) / cursor[-1]
    gain = [0, -0.5, -0.2, 0.5, 1.1, 0] if question else [0, 0.6, 1, 0, -0.6, -1.2]
    if quiet:
        gain = [0, 0.1, 0.5, -0.2, -1, -2]
    samples = np.interp(cursor, np.arange(len(pcm)), pcm) * 10 ** (np.interp(t, knots, gain) / 20)
    return AudioSegment(
        np.clip(samples, -32768, 32767).astype("<i2").tobytes(), sample_width=2, frame_rate=SR, channels=1
    )


def timeline(path):
    def ms(t):
        h, m, s, f = map(int, re.split("[:,]", t))
        return ((h * 60 + m) * 60 + s) * 1000 + f

    result = []
    for block in path.read_text().strip().split("\n\n"):
        _, times, line = block.split("\n", 2)
        start, end = map(ms, times.split(" --> "))
        result.append((start, end, line))
    return result


def read_line(parts, available, *, expressive=False):
    takes = []
    for voice, text, rate, pitch, level, pause in parts:
        take = asyncio.run(neural_take(text, voice, f"{rate:+d}%", f"{pitch:+d}Hz", OUT / "preview-voices"))
        if expressive:
            take = inflect(take, text, level < -1)
        take = take.apply_gain(min(-19 + level - take.dBFS, -3 - take.max_dBFS))
        takes.append(take.fade_in(7).fade_out(18))
    pauses = [p[-1] for p in parts]
    duration = sum(map(len, takes))
    # Spend spare time on pauses, not slowed vowels. Shorten rests before speeding up speech.
    rests = min(sum(pauses) + 130, max(70, available - duration))
    if duration > available - rests:
        speed = duration / (available - rests - 20)
        if speed > 1.13:
            raise ValueError(f"Re-direct phrase, needs {speed:.2f}x: {parts}")
        for j, take in enumerate(takes):
            pcm = subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "s16le",
                    "-ar",
                    str(SR),
                    "-ac",
                    "1",
                    "-i",
                    "-",
                    "-af",
                    f"atempo={speed}",
                    "-f",
                    "s16le",
                    "-",
                ],
                input=take.raw_data,
                capture_output=True,
                check=True,
            ).stdout
            takes[j] = AudioSegment(pcm, frame_rate=SR, sample_width=2, channels=1)
    slack = available - sum(map(len, takes))
    if slack < 0:
        raise ValueError("Voice exceeded cue")
    audio = AudioSegment.silent(available, frame_rate=SR)
    lead = min(85, max(0, slack - sum(pauses)) // 2)
    pos = lead
    for take, pause in zip(takes, pauses, strict=True):
        assert pos + len(take) <= available
        audio = audio.overlay(take, position=pos)
        pos += len(take) + round((slack - lead) * pause / sum(pauses))
    return audio


def courtyard_bed(voice, cues):
    """Sparse plucked chords and ceramic accents; leave questions open."""
    track = np.asarray(voice.get_array_of_samples(), dtype=float) / 32768
    bed = np.zeros_like(track)

    def ring(at, hz, amp, decay, slide=0):
        wave = bed[round(at * SR) : round((at + 2) * SR)]
        t = np.arange(len(wave)) / SR
        wave += (
            amp * np.sin(2 * np.pi * (hz * t + slide * t * t)) * np.exp(-decay * t) * np.minimum(1, t * 170)
        )

    for i, root in [
        (0, 220),
        (2, 146.83),
        (4, 164.81),
        (6, 196),
        (8, 220),
        (11, 146.83),
        (12, 164.81),
        (14, 196),
        (15, 220),
        (16, 146.83),
    ]:
        at = cues[i][0] / 1000
        for n, ratio in enumerate((1, 1.5, 2, 3)):
            ring(at + 0.04 * n, root * ratio, 0.019 / (1 + 0.42 * n), 2.4 + n * 0.35)
            ring(at + 0.04 * n, root * ratio * 2.008, 0.005, 5)
    for i in (3, 7, 9, 16):
        at = cues[i][1] / 1000 - 0.22
        ring(at, 482, 0.035, 11, 750)
        ring(at, 945, 0.012, 14, 920)
    t = np.arange(len(track)) / SR
    bed *= np.interp(t, [0, 1, 24.9, 25.55, 30.15, 30.4, 51.6, 52.06], [0.65, 0.8, 0.8, 0, 0, 0.9, 0.7, 0])
    return track + bed


def mix(voice, cues, story):
    if story:
        shots = [s for group in SHOTS for s in group]
        beats = [(shot, a / 1000, b / 1000, text) for shot, (a, b, text) in zip(shots, cues, strict=True)]
        mono = np.asarray(score(voice, beats, True).get_array_of_samples(), dtype=float) / 32768
    else:
        mono = courtyard_bed(voice, cues)
    # Short early reflections behind the dialogue, a larger room for the cinema.
    stereo = np.column_stack((mono, mono))
    for j, delay in enumerate((27, 39, 53, 72) if story else (14, 21, 34, 47)):
        shift = round(SR * delay / 1000)
        stereo[shift:, j % 2] += mono[:-shift] * (0.052 if story else 0.029) * 0.7**j
    return stereo.astype("<f4").tobytes()


def perform(story, male=False, audition=False):
    stem = "third-bell-reel" if story else "clay-pot-short"
    source = OUT / (stem + "-review.mp4")
    cues = timeline(source.with_suffix(".ta.srt"))
    assert len(cues) == len(STORY if story else SCIENCE)
    voice = AudioSegment.silent(0, frame_rate=SR)
    first = 17 if audition else 0
    speaker = ANBU if audition else VALLUVAR
    for i, (start, end, text) in enumerate(cues[first:], first + 1):
        parts = male_direction(story, i, text, speaker) if male else direction(story, i, text)
        if tokens(text) != tokens(" ".join(p[1] for p in parts)) or start - cues[first][0] != len(voice):
            raise ValueError("Unexpected script or timing")
        voice += read_line(parts, end - start, expressive=male)
        print(stem, i, end, flush=True)
    target = OUT / (stem + ("-male.mp4" if male else "-expressive.mp4"))
    filters = (
        "highpass=f=68,equalizer=f=260:t=q:w=1.2:g=1.1,equalizer=f=4200:t=q:w=1.4:g=-1.2,"
        "acompressor=threshold=0.17:ratio=1.7:attack=18:release=155,"
        "loudnorm=I=-15:TP=-2:LRA=10"
    )
    if audition:
        voice = AudioSegment.silent(cues[first][0], frame_rate=SR) + voice
        sample = mix(voice, cues, story)[cues[first][0] * SR // 1000 * 2 * np.dtype("<f4").itemsize :]
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "f32le",
                "-ar",
                str(SR),
                "-ac",
                "2",
                "-i",
                "-",
                "-af",
                filters,
                "-ar",
                "48000",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(OUT / (stem + "-anbu.m4a")),
            ],
            input=sample,
            check=True,
        )
        return
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-i",
            str(source),
            "-f",
            "f32le",
            "-ar",
            str(SR),
            "-ac",
            "2",
            "-i",
            "-",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-af",
            filters,
            "-ar",
            "48000",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(target),
        ],
        input=mix(voice, cues, story),
        check=True,
    )
    for lang in ("ta", "en"):
        shutil.copyfile(source.with_suffix(f".{lang}.srt"), target.with_suffix(f".{lang}.srt"))
    start, end = (cues[17][0], cues[-1][1]) if story else (cues[9][0], cues[12][1])
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-ss",
            str(start / 1000),
            "-i",
            str(target),
            "-t",
            str((end - start) / 1000),
            "-vn",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(target.with_suffix(".m4a")),
        ],
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=["story", "science"])
    parser.add_argument("--male", action="store_true", help="Use a solo male storyteller")
    parser.add_argument("--audition", action="store_true", help="Compare Anbu on the final story exchange")
    args = parser.parse_args()
    if args.audition and args.role != "story":
        parser.error("The audition uses the story climax")
    perform(args.role == "story", args.male or args.audition, args.audition)
