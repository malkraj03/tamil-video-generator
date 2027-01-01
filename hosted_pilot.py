"""Private hosted pilot. Optional encrypted take recovery, never a release."""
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
from checkpoint_storage import BUCKET, PREFIX, _client, resolve, store
from daily_state import _cipher
from film_art import SHOTS
from motion_preview import render
from reel_rehearsal import inspect_preview
from render_review import digest, playback_proxies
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


class PrivateTakes:
    """One content-addressed encrypted take per revision/line, with no mutable head."""
    def __init__(self, settings):
        self.client = _client(settings)

    def lookup(self, key):
        name = f"pilot-{key.hex()}.json"
        prefix = f"v1/{name}/"
        listing = self.client.list_objects_v2(Bucket=BUCKET, Prefix=prefix, MaxKeys=2)
        matches = listing.get("Contents", [])
        if listing.get("IsTruncated", True) or len(matches) > 1:
            raise ValueError("Ambiguous pilot recovery")
        if not matches:
            return None
        item = matches[0]
        if not item["Key"].startswith(prefix) or not 0 < item["Size"] <= 1024**2:
            raise ValueError("Invalid private take")
        return resolve(PREFIX + item["Key"][len(prefix):].encode(), name)

    def save(self, key, token):
        listing = self.client.list_objects_v2(Bucket=BUCKET)
        items = listing.get("Contents", [])
        if (listing.get("IsTruncated", True) or sum(x["Size"] for x in items) + len(token) > 750 * 1024**2
                or sum(x["Size"] for x in items if x["Key"].startswith("v1/pilot-")) + len(token) > 24 * 1024**2):
            raise ValueError("Private take storage limit")
        store(token, f"pilot-{key.hex()}.json")


class Recordings:
    """Only verified takes survive a worker restart on this runner."""
    def __init__(self, folder, cipher, revision, pilot, remote=None):
        self.folder = folder
        self.cipher = cipher
        self.identity = (revision, pilot, REVISION)
        self.remote = remote

    def take(self, index, line, voice):
        key = hashlib.sha256(json.dumps([self.identity, index, line]).encode()).digest()
        target = self.folder / f"{index}.enc"
        if target.is_symlink():
            raise ValueError("Invalid pilot checkpoint")
        token = None
        if not target.exists() and self.remote:
            token = self.remote.lookup(key)
        if not target.exists() and token is None:
            audio = voice(line)
            if voice.holds or not audio or len(audio) > 12500:
                raise ValueError(f"Speech held at line {index}")
            stream = io.BytesIO()
            audio.export(stream, format="wav")
            token = self.cipher.encrypt(key + stream.getvalue())
            if len(token) > 1024 * 1024:
                raise ValueError("Pilot checkpoint too large")
            if self.remote:
                self.remote.save(key, token)
        if token is None:
            if target.stat().st_size > 1024 * 1024:
                raise ValueError("Oversized pilot checkpoint")
            token = target.read_bytes()
        if len(token) > 1024 * 1024:
            raise ValueError("Oversized pilot checkpoint")
        data = self.cipher.decrypt(token)
        if data[:32] != key:
            raise ValueError("Stale or reordered pilot checkpoint")
        audio = AudioSegment.from_wav(io.BytesIO(data[32:]))
        if not target.exists():
            with tempfile.NamedTemporaryFile(dir=self.folder, delete=False) as out:
                out.write(token)
            Path(out.name).replace(target)
        return audio


def rehearse(folder, models, env, cipher):
    pilot = admission(env)
    lines = dialogue(first_season.pilot())
    remote = None
    if env.get("PRIVATE_TAKE_RECOVERY") == "true":
        if not env.get("CHECKPOINT_STORAGE") or not env.get("STATE_ENCRYPTION_KEY"):
            raise ValueError("Private take storage not configured")
        remote = PrivateTakes(env["CHECKPOINT_STORAGE"])
        cipher = _cipher()
    cache = Recordings(folder, cipher, env["GITHUB_SHA"], pilot, remote)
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
                    pilot_sha256=pilot, sha256=digest(path), playback=playback_proxies(path),
                    captions={lang: digest(path.with_suffix(f".{lang}.srt")) for lang in ("ta", "en")})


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
