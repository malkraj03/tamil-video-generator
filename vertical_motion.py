"""Plan animation against verified narration, never the preview dub or its timings."""

import json
import math
import re
import subprocess
from itertools import pairwise
from pathlib import Path

import numpy as np
import skia as sk
from pydub import AudioSegment

import first_season
import illustration
import pilot_motion
from film_art import SHOTS, Art, compose
from resilience import RejectedOutput
from science_motion import EARTH_CREDIT, MAP_CREDIT, diagram
from speech_verification import spoken_tokens

FPS = 30


def directed_plan(scenes, native=None):
    """Resolve recurring props even in shots that have a native character rig."""
    library, plan = {}, []
    for i, scene in enumerate(scenes):
        group = native[i] if native else None
        custom = illustration.compile_scene(scene, library) if "motion" in scene else None
        if group and group[0][0] is not None:
            plan.append(group)
        elif custom:
            plan.append([(custom, scene["narration"])])
        else:
            raise RejectedOutput(f"Scene {i + 1} needs directed animation; no stock substitution")
    preflight(plan)
    return plan


def character_plan(episode):
    if episode.get("series_id") == "third-bell-s1" and episode.get("part_number", 0) > 1:
        if episode.get("series_bible", {}).get("cast") != first_season.BIBLE["cast"]:
            return None
        plan = [[(portrait(scene, i), scene["narration"])] for i, scene in enumerate(episode["scenes"])]
        return plan if any(group[0][0] for group in plan) else None
    if not pilot_motion.matches(episode):
        return None
    # A rewrite can change the action, even if the visual search terms survive.
    approved = episode["scenes"]
    source = first_season.pilot()["scenes"]
    if any(
        s["narration"].split() != ref["narration"].split()
        or s.get("characters") != ref["characters"]
        or s.get("location") != ref["location"]
        for s, ref in zip(approved, source, strict=True)
    ):
        return None
    return [
        [
            (shot, line)
            for shot, line in zip(
                group, re.split(r"(?<=[.?!])\s+|(?<=’)\s+", scene["narration"]), strict=True
            )
        ]
        for group, scene in zip(SHOTS, approved, strict=True)
    ]


def portrait(scene, index):
    name = scene.get("portrait_of")
    if (
        name not in ("Ravi", "Meena")
        or scene.get("characters") != [name]
        or not re.search(r"\b(cinema|theatre|theater|auditorium)\b", scene.get("location", ""), re.IGNORECASE)
    ):
        return None
    mood = scene.get("emotion", "").casefold()
    return {
        "actor": name,
        "speaking": scene.get("speaker") == name,
        "index": index,
        "startled": bool(re.search("fear|panic|shock|alarm|surprise", mood)),
        "downcast": bool(re.search("sad|regret|grief|loss|sorrow", mood)),
    }


def pose(art, shot, t, u, clock, level):
    if isinstance(shot, str):
        compose(art, shot, t, u, clock, level)
        return
    if "layers" in shot:
        illustration.draw(art, shot, u, clock, level=level)
        return
    if "diagram" in shot:
        # Keep the orbital path between the beat card and subtitle strip.
        diagram(art, shot, u, clock, inset=True)
        return
    older = shot["actor"] == "Ravi"
    phase = clock + shot["index"] * 0.73
    art.theatre(phase)
    with art.at(245 + 45 * u, 391 + 6 * math.sin(phase), 1.21 + 0.26 * u, -4 + 5 * u, older):
        art.person(
            phase,
            older,
            look=9 * math.cos(phase),
            down=9 if shot["downcast"] else -3,
            talk=level if shot["speaking"] else 0,
            shock=0.9 if shot["startled"] else 0.1,
            tilt=8 * math.sin(phase * 0.7),
        )
    art.atmosphere(phase)


def _subject_frames(surface, art, shot):
    frames = []
    relative = []
    for u in (0, 0.2, 0.4, 0.6, 0.8, 1):
        poses = [illustration.interpolate(layer["poses"], u) for layer in shot["layers"]]
        # Discount a common camera-like pan, scale and rotation.
        x, y, scale, angle = poses[0]
        rotation = complex(math.cos(math.radians(angle)), -math.sin(math.radians(angle)))
        relative.append(
            [(complex(px - x, py - y) * rotation / scale, tilt - angle) for px, py, size, tilt in poses[1:]]
        )
        with art.at(0, 0, 0.2):
            illustration.draw(art, shot, u, 0, isolate=True)
        frames.append(surface.makeImageSnapshot().toarray()[42:106, 10:91, :3].astype(np.int16))
    if np.allclose(relative, relative[0], atol=0.01) or all(
        all((p[0], p[1], p[3]) == (poses[0][0], poses[0][1], poses[0][3]) for p in poses)
        for poses in (layer["poses"] for layer in shot["layers"])
    ):
        raise RejectedOutput("Illustration has only camera movement")
    if sum(np.count_nonzero(np.max(np.abs(a - b), axis=2) > 14) >= 24 for a, b in pairwise(frames)) < 2:
        raise RejectedOutput("No sustained visible action above the subtitles")
    return tuple((f // 16).astype(np.uint8).tobytes() for f in frames)


def preflight(plan):
    """Check for static or repeated panels before TTS."""
    seen = set()
    surface = sk.Surface(108, 192)
    art = Art(surface.getCanvas())
    for group in plan:
        if group[0][0] is None:
            raise RejectedOutput("Missing directed animation")
        frames = []
        for shot, _ in group:
            if isinstance(shot, dict) and "layers" in shot:
                frames.extend(_subject_frames(surface, art, shot))
                continue
            for t in (0.35, 1.1):
                with art.at(0, 0, 0.2):
                    pose(art, shot, t, t / 2, t, 0)
                frames.append(surface.makeImageSnapshot().tobytes())
            if frames[-1] == frames[-2]:
                raise ValueError("Static animation")
        if tuple(frames) in seen:
            raise ValueError("Repeated animation")
        seen.add(tuple(frames))


def align(audio, plan):
    """Estimate cuts inside a cue only when two visual beats share that cue."""
    story = audio.section == "Story"
    ids = [idx for idx, _ in audio.visual_shots]
    parts = [(idx, shot, line) for idx in ids for shot, line in plan[idx]]
    script = spoken_tokens(audio.sentence, story)
    if (
        not script
        or spoken_tokens(" ".join(line for _, _, line in parts), story) != script
        or spoken_tokens(" ".join(c["text"] for c in audio.spoken_cues), story) != script
    ):
        raise ValueError("Animation plan does not match verified speech")
    marks = [0.0]
    for cue in audio.spoken_cues:
        count = len(spoken_tokens(cue["text"], story))
        for n in range(1, count + 1):
            marks.append(cue["start"] + (cue["end"] - cue["start"]) * n / count)
    weights = [len(spoken_tokens(line, story)) for _, _, line in parts]
    if not all(weights) or sum(weights) != len(marks) - 1:
        # Number words can normalize across a cue boundary. The entire
        # transcript already matched; only timing needs interpolation.
        if not all(weights):
            raise ValueError("Empty animation beat")
        marks = [audio.duration_s * i / sum(weights) for i in range(sum(weights) + 1)]
    cursor = 0
    cuts = []
    for (idx, shot, _), count in zip(parts, weights, strict=True):
        start = marks[cursor]
        cursor += count
        end = marks[cursor] if cursor < len(marks) - 1 else audio.duration_s
        if end <= start:
            raise ValueError("Invalid animation duration")
        cuts.append((idx, shot, start, end))
    audio.shot_weights = tuple((idx, sum(b - a for i, _, a, b in cuts if i == idx)) for idx in ids)
    return cuts


def draw_scene(path, cuts, voice, gap, clock):
    surface = sk.Surface(1080, 1920)
    art = Art(surface.getCanvas())
    fmt = {sk.ColorType.kRGBA_8888_ColorType: "rgba", sk.ColorType.kBGRA_8888_ColorType: "bgra"}[
        surface.makeImageSnapshot().colorType()
    ]
    duration = cuts[-1][3] - cuts[0][2] + gap
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        fmt,
        "-s",
        "1080x1920",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "2",
        "-preset",
        "veryfast",
        "-crf",
        "16",
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for frame in range(math.ceil(max(duration, 2) * FPS)):
            t = cuts[0][2] + frame / FPS
            _, shot, start, end = next((cut for cut in cuts if t < cut[3]), cuts[-1])
            ms = round(t * 1000)
            level = min(1, voice[ms : ms + 60].rms / 2800) if ms < len(voice) else 0
            with art.at(0, 0, 2):
                pose(art, shot, t - start, min(1, (t - start) / (end - start)), clock + t, level)
            proc.stdin.write(surface.makeImageSnapshot().tobytes())
    if proc.returncode:
        raise RuntimeError("Character animation encoding failed")
    path.with_suffix(".json").write_text(
        json.dumps(
            {
                "source": ",".join(_credit(s) for _, s, _, _ in cuts),
                "license": ("NASA imagery; original animated diagram; https://www.nasa.gov/nasa-brand-center/images-and-media/"
                            if any(isinstance(s, dict) and "diagram" in s for _, s, _, _ in cuts)
                            else "Original procedural artwork"),
            }
        )
    )


def _credit(shot):
    if isinstance(shot, str):
        return "film_art.py:" + shot
    if "layers" in shot:
        return "illustration.py:" + shot["set"]
    if "diagram" in shot:
        return "science_motion.py:" + shot["diagram"] + "; " + MAP_CREDIT + "; " + EARTH_CREDIT
    return "film_art.py:" + shot["actor"]


def render(root, audios, chapters):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    paths = []
    clock = 0
    for audio, cuts in zip(audios, chapters, strict=True):
        with audio.audio_path.open("rb") as recording:
            voice = AudioSegment.from_file(recording)
        for idx, _ in audio.visual_shots:
            if idx != len(paths):
                raise ValueError("Animation requires ordered, contiguous scenes")
            path = root / f"scene-{idx}.mp4"
            group = [cut for cut in cuts if cut[0] == idx]
            draw_scene(path, group, voice, audio.gap_after_s if idx == cuts[-1][0] else 0, clock)
            paths.append(path)
        clock += audio.clip_duration_s
    return paths
