"""Credential-free hosted pilot. No platform, bucket, or live state access."""
import hashlib
import io
import json
import os
import re
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet
from pydub import AudioSegment

import first_season
from ada_trial import REVISION, TamilVoice
from film_art import SHOTS
from motion_preview import render
from reel_rehearsal import inspect_preview
from render_review import digest
from screenplay_engine import verify_narration


def admission(env):
    episode = first_season.pilot()
    digest = hashlib.sha256(json.dumps(episode, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if (env.get("DRY_RUN") != "true" or env.get("STUDIO_MODE") != "local"
            or env.get("ENABLE_AUTONOMOUS_PUBLISHING", "false") != "false"
            or env.get("CLOUD_PUBLISH", "false") != "false"
            or env.get("PILOT_DIGEST") != digest or env.get("ADA_RESULT") != "passed"
            or not re.fullmatch("[0-9a-f]{40}", env.get("GITHUB_SHA", ""))):
        raise ValueError("No matching private pilot qualification")
    return digest


def dialogue(episode):
    lines = []
    for shots, scene in zip(SHOTS, episode["scenes"], strict=True):
        parts = re.split(r"(?<=[.?!])\s+|(?<=’)\s+", scene["narration"])
        if len(parts) != len(shots) or not all(parts):
            raise ValueError("Pilot line count differs from animation")
        lines.extend(parts)
    verify_narration(" ".join(lines), episode["scenes"])
    return lines


class Recordings:
    """Only verified takes survive a worker restart on this runner."""
    def __init__(self, folder, cipher, revision, pilot):
        self.folder = folder
        self.cipher = cipher
        self.identity = (revision, pilot, REVISION)

    def take(self, index, line, voice):
        key = hashlib.sha256(json.dumps([self.identity, index, line]).encode()).digest()
        target = self.folder / f"{index}.enc"
        if target.is_symlink():
            raise ValueError("Invalid pilot checkpoint")
        if not target.exists():
            audio = voice(line)
            if voice.holds or not audio or len(audio) > 12500:
                raise ValueError(f"Speech held at line {index}")
            stream = io.BytesIO()
            audio.export(stream, format="wav")
            token = self.cipher.encrypt(key + stream.getvalue())
            if len(token) > 1024 * 1024:
                raise ValueError("Pilot checkpoint too large")
            with tempfile.NamedTemporaryFile(dir=self.folder, delete=False) as out:
                out.write(token)
            Path(out.name).replace(target)
        if target.stat().st_size > 1024 * 1024:
            raise ValueError("Oversized pilot checkpoint")
        data = self.cipher.decrypt(target.read_bytes())
        if data[:32] != key:
            raise ValueError("Stale or reordered pilot checkpoint")
        return AudioSegment.from_wav(io.BytesIO(data[32:]))


def rehearse(folder, models, env, cipher):
    pilot = admission(env)
    lines = dialogue(first_season.pilot())
    cache = Recordings(folder, cipher, env["GITHUB_SHA"], pilot)
    # The normal audition also writes an unencrypted take ZIP. Keep it temporary.
    with tempfile.TemporaryDirectory(dir=folder) as work:
        voice = TamilVoice(models / "ada", Path(work))
        takes = [cache.take(i, line, voice) for i, line in enumerate(lines, 1)]
    pending = iter(zip(lines, takes, strict=True))

    def playback(line):
        expected, audio = next(pending)
        if expected != line:
            raise ValueError("Pilot changed after speech review")
        return audio

    with tempfile.TemporaryDirectory(dir=folder) as work:
        path, timeline = render(preview=Path(work), narrator=playback)
        if next(pending, None) is not None or [entry[3] for entry in timeline] != lines:
            raise ValueError("Incomplete pilot timeline")
        inspect_preview(path, timeline)
        return dict(release_eligible=False, shots=len(lines), revision=env["GITHUB_SHA"],
                    sha256=digest(path))


if __name__ == "__main__":
    os.umask(0o077)
    folder = Path(os.environ["RUNNER_TEMP"]) / "hosted-pilot"
    folder.mkdir(mode=0o700, exist_ok=True)
    key = folder / "runner.key"
    if not key.exists():
        with key.open("xb") as stream:
            stream.write(Fernet.generate_key())
    result = rehearse(folder, Path(os.environ["STUDIO_MODELS"]), os.environ, Fernet(key.read_bytes()))
    print("::notice::Private technical inspection only: " + json.dumps(result))
