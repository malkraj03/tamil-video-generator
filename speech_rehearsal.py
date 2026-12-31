"""Fixed Tamil integration fixtures. This entry point cannot create a release."""
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

from checkpoint_storage import PREFIX, store
from daily_state import _cipher, decrypt_snapshot
from scripts.cloud_models import SNAPSHOTS
from speech_verification import comparison, tokens


CASES = {
    "measurement": ("அந்த ஊரில் பன்னிரண்டு கிணறுகள் இருந்தன. இப்போது ஏழு மட்டுமே உள்ளன. காரணம் தெரியவில்லை.",
                    "She speaks clearly at a measured pace, like a documentary narrator."),
    "story": ("கதவைத் திறந்ததும் மீனா அப்படியே நின்றாள். உள்ளே யாரும் இல்லை.",
              "She tells a suspenseful story with a brief pause between sentences."),
    "mixed": ("அந்த audio file நேற்று இரவு வரை இருந்தது. இன்று அதைக் காணவில்லை.",
              "She speaks conversationally, with a concerned tone."),
}
NAME = "speech-rehearsal.json"
LIMIT = 8 * 1024 * 1024


def worker(python, **job):
    env = {k: os.environ[k] for k in ("HOME", "PATH", "STUDIO_MODELS")}
    env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", OMP_NUM_THREADS="2")
    proc = subprocess.run([python, str(Path(__file__).with_name("studio_media.py"))],
                          input=json.dumps(job), text=True, stdout=subprocess.PIPE,
                          timeout=600, check=True, env=env)
    return json.loads(proc.stdout)["response"]


def assess(text, encoded, cues):
    raw = base64.b64decode(encoded, validate=True)
    with wave.open(io.BytesIO(raw)) as wav:
        if wav.getsampwidth() != 2 or wav.getnchannels() != 1:
            raise ValueError("Expected mono PCM16")
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        if not samples.size or samples.size != wav.getnframes():
            raise ValueError("Incomplete recording")
        duration = samples.size / wav.getframerate()
    heard = " ".join(c["text"].strip() for c in cues)
    peak = int(np.abs(samples.astype(np.int32)).max())
    timing = bool(cues)
    end = 0
    for cue in cues:
        timing &= end <= cue["start"] < cue["end"] <= duration + 0.1 and bool(cue["text"].strip())
        end = cue["end"]
    exact = tokens(text) == tokens(heard)
    return dict(wav=encoded, sha256=hashlib.sha256(raw).hexdigest(), duration=round(duration, 3),
                peak=peak, transcript=heard, comparison=comparison(text, heard),
                matched=exact and timing and 0 < peak < 32767)


def rehearse():
    results = {}
    for case, (text, style) in CASES.items():
        wav = worker(os.environ["STUDIO_SPEECH_PYTHON"], role="speech", model="indic-parler",
                     text=text, speaker="Jaya", style=style)
        cues = worker(os.environ["STUDIO_ASR_PYTHON"], role="asr", model="whisper-ta", audio=wav)
        results[case] = assess(text, wav, json.loads(cues))
    return dict(kind="speech-test-only", revision=os.environ["GITHUB_SHA"], speaker="Jaya",
                models={k: SNAPSHOTS[k] for k in ("indic-parler", "description", "whisper-ta")},
                cases=results)


def archive(report):
    if not os.getenv("STATE_ENCRYPTION_KEY"):
        raise ValueError("Dedicated encryption key required")
    encrypted = _cipher().encrypt(json.dumps(report, ensure_ascii=False).encode())
    if len(encrypted) > LIMIT:
        raise ValueError("Speech report exceeds the test storage limit")
    return store(encrypted, NAME)[len(PREFIX):].decode().strip()


def restore(digest, folder):
    if not os.getenv("STATE_ENCRYPTION_KEY"):
        raise ValueError("Dedicated encryption key required")
    report = json.loads(decrypt_snapshot(PREFIX + digest.encode(), NAME))
    if report["kind"] != "speech-test-only" or report["cases"].keys() != CASES.keys():
        raise ValueError("Wrong test report")
    folder.mkdir(mode=0o700)
    for case, item in report["cases"].items():
        raw = base64.b64decode(item.pop("wav"), validate=True)
        if hashlib.sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError("Audio digest mismatch")
        (folder / (case + ".wav")).write_bytes(raw)
    (folder / NAME).write_text(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["run"]:
        Path(os.environ["SPEECH_REPORT"]).write_text(json.dumps(rehearse(), ensure_ascii=False))
    elif sys.argv[1:] == ["archive"]:
        report = json.loads(Path(os.environ["SPEECH_REPORT"]).read_text())
        digest = archive(report)
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
            print("### Tamil speech test only - no release", file=summary)
            print("Encrypted report SHA-256:", digest, file=summary)
            for key, item in report["cases"].items():
                print(f"- {key}: {'match' if item['matched'] else 'hold'}", file=summary)
        if not all(item["matched"] for item in report["cases"].values()):
            raise SystemExit("Speech mismatch or invalid recording; candidate held")
    elif len(sys.argv) == 4 and sys.argv[1] == "restore":
        restore(sys.argv[2], Path(sys.argv[3]))
    else:
        raise SystemExit("Use run, archive or restore DIGEST NEW_DIRECTORY")
