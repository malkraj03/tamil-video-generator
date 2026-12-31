"""Fixed Tamil integration fixtures. This entry point cannot create a release."""
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import wave
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from checkpoint_storage import PREFIX, store
from daily_state import _cipher, decrypt_snapshot
from scripts.cloud_models import SNAPSHOTS
from speech_verification import comparison, tokens
from tamil_asr_probe import REPO, REVISION, second_reading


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
SPEAKERS = ("Jaya", "Kavitha")


def worker(python, **job):
    env = {k: os.environ[k] for k in ("HOME", "PATH", "STUDIO_MODELS")}
    env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", OMP_NUM_THREADS="2")
    proc = subprocess.run([python, str(Path(__file__).with_name("studio_media.py"))],
                          input=json.dumps(job), text=True, stdout=subprocess.PIPE,
                          timeout=600, check=True, env=env)
    return json.loads(proc.stdout)["response"]


def edit_positions(expected, heard):
    """One-based positions only. Never put recognized words in workflow notices."""
    return [f"{op}@{i+1}:{j-i}/{end-start}"
            for op, i, j, start, end in SequenceMatcher(None, expected, heard, autojunk=False).get_opcodes()
            if op != "equal"]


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
    expected, actual = tokens(text), tokens(heard)
    issues = []
    if expected != actual:
        issues.append("transcript")
        if "".join(expected) == "".join(actual):
            issues.append("word boundaries")
        if [t for t in expected if t.endswith(("இல்லை", "வில்லை"))] != [
                t for t in actual if t.endswith(("இல்லை", "வில்லை"))]:
            issues.append("possible negation change")
    if [w for w in expected if w.isdecimal()] != [w for w in actual if w.isdecimal()]:
        issues.append("numbers")
    if [w for w in expected if w.isascii() and w.isalpha()] != [w for w in actual if w.isascii() and w.isalpha()]:
        issues.append("English")
    if not timing:
        issues.append("timing")
    if peak == 0 or peak >= 32767:
        issues.append("silence" if not peak else "clipping")
    rms = float(np.sqrt(np.mean(samples.astype(np.float64)**2)))
    if rms < 100:
        issues.append("low level")
    return dict(wav=encoded, sha256=hashlib.sha256(raw).hexdigest(), duration=round(duration, 3),
                peak=peak, rms=round(rms, 2), transcript=heard, comparison=comparison(text, heard),
                cues=cues, edits={"Whisper": edit_positions(expected, actual)}, issues=issues, matched=not issues)


def audition(case, speaker):
    text, style = CASES[case]
    history = []
    for attempt in range(2):
        if attempt:
            style += " She articulates each word distinctly at a slightly slower pace with natural pauses."
        wav = worker(os.environ["STUDIO_SPEECH_PYTHON"], role="speech", model="indic-parler",
                     text=text, speaker=speaker, style=style)
        cues = worker(os.environ["STUDIO_ASR_PYTHON"], role="asr", model="whisper-ta", audio=wav)
        item = assess(text, wav, json.loads(cues))
        if case != "mixed":
            other = second_reading(wav, os.environ["STUDIO_SPEECH_PYTHON"])
            item["ctc_transcript"] = other
            item["edits"]["CTC"] = edit_positions(tokens(text), tokens(other))
            if tokens(other) != tokens(text):
                item["issues"].append("Tamil ASR")
            if [w for w in tokens(other) if w.isdecimal()] != [w for w in tokens(text) if w.isdecimal()]:
                item["issues"].append("CTC numbers")
            if tokens(other) != tokens(item["transcript"]):
                item["issues"].append("ASR disagreement")
        item["matched"] = not item["issues"]
        history.append({k: item[k] for k in ("sha256", "issues", "peak", "duration", "edits")})
        if item["matched"]:
            break
    item["attempts"] = history
    return item


def rehearse(speaker):
    if speaker not in SPEAKERS:
        raise ValueError("Unknown audition voice")
    results = {}
    for case in CASES:
        results[case] = audition(case, speaker)
    return dict(kind="speech-test-only", revision=os.environ["GITHUB_SHA"], speaker=speaker,
                models={**{k: SNAPSHOTS[k] for k in ("indic-parler", "description", "whisper-ta")},
                        "tamil-ctc": [REPO, REVISION]},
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
        for voice in SPEAKERS:
            report = rehearse(voice)
            target = Path(os.environ["SPEECH_REPORT"] + voice)
            temporary = target.with_suffix(".tmp")
            temporary.write_text(json.dumps(report, ensure_ascii=False))
            temporary.replace(target)
    elif sys.argv[1:] == ["archive"]:
        held = []
        for voice in SPEAKERS:
            target = Path(os.environ["SPEECH_REPORT"] + voice)
            if not target.is_file():
                held.append(voice)
                continue
            report = json.loads(target.read_text())
            if (report["speaker"] != voice or report["revision"] != os.environ["GITHUB_SHA"]
                    or report["cases"].keys() != CASES.keys()):
                raise ValueError("Incomplete audition")
            digest = archive(report)
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
                print(f"### {voice} speech test only - no release", file=summary)
                print("Encrypted report SHA-256:", digest, file=summary)
                for key, item in report["cases"].items():
                    status = "match" if item["matched"] else "hold: " + ", ".join(item["issues"])
                    line = f"{voice} / {key}: {status} ({len(item['attempts'])} takes)"
                    for engine, edits in item.get("edits", {}).items():
                        line += f"; {engine}: {', '.join(edits[:5]) or 'exact'}"
                    print("- " + line, file=summary)
                    print("::notice::" + line)
            if not all(item["matched"] for item in report["cases"].values()):
                held.append(voice)
        if held:
            raise SystemExit("Speech candidates held: " + ", ".join(held))
    elif len(sys.argv) == 4 and sys.argv[1] == "restore":
        restore(sys.argv[2], Path(sys.argv[3]))
    else:
        raise SystemExit("Use run, archive or restore DIGEST NEW_DIRECTORY")
