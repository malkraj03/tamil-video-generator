"""Read a private speech report without exporting audio or recognized text."""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
from difflib import SequenceMatcher
from pathlib import Path

from checkpoint_storage import PREFIX
from daily_state import decrypt_snapshot
from speech_rehearsal import CASES, NAME
from speech_verification import tokens


def second_reading(encoded):
    env = dict(PATH=os.environ["PATH"], HOME=os.environ["HOME"], HF_HUB_OFFLINE="1",
               TRANSFORMERS_OFFLINE="1", OMP_NUM_THREADS="2")
    result = subprocess.run([sys.executable, str(Path(__file__).with_name("tamil_asr_probe.py")),
                             "read", os.environ["TAMIL_ASR_DIR"]], input=encoded, text=True,
                            capture_output=True, check=True, timeout=180, env=env)
    return json.loads(result.stdout)


def numbers(words):
    return [word for word in words if word.isdecimal()]


def diagnose(expected, item, reader=None):
    raw = base64.b64decode(item["wav"], validate=True)
    if hashlib.sha256(raw).hexdigest() != item["sha256"]:
        raise ValueError("Audio digest mismatch")
    left, right = tokens(expected), tokens(item["transcript"])
    issues = []
    if not right:
        issues.append("empty transcript")
    elif left != right:
        edits = SequenceMatcher(None, left, right, autojunk=False).get_opcodes()
        op, first = next((op, i) for op, i, *_ in edits if op != "equal")
        issues.append(f"transcript mismatch at token {first + 1} ({op})")
        if numbers(left) != numbers(right):
            issues.append("number mismatch")
        if [t for t in left if t.isalpha() and t.isascii()] != [t for t in right if t.isalpha() and t.isascii()]:
            issues.append("English token mismatch")
            if any(w in right for w in ("ஆடியோ", "ஃபைல்", "பைல்")):
                issues.append("possible Tamil transliteration")
    if item["peak"] == 0:
        issues.append("silence")
    elif item["peak"] >= 32767:
        issues.append("peak at PCM limit")
    # The original report retained only the aggregate verdict, not the cue timestamps.
    if not item["matched"] and not issues:
        issues.append("timing check failed (inferred)")
    if reader and left != right:
        if any(word.isascii() and word.isalpha() for word in left):
            issues.append("Tamil-only ASR not applicable to mixed speech")
        else:
            other = tokens(reader(item["wav"]))
            if not other:
                issues.append("second ASR empty")
            elif other == left:
                issues.append("second ASR matches script; Whisper differs")
            elif other == right:
                issues.append("both recognizers returned the same mismatch")
            else:
                issues.append("recognizers disagree; neither matches script")
            if other and numbers(left):
                issues.append("second ASR numbers match" if numbers(other) == numbers(left)
                              else "second ASR numbers differ or missing")
    return "; ".join(issues) or "no mismatch detected"


def summary(digest, revision, reader=None):
    if not os.getenv("STATE_ENCRYPTION_KEY") or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Missing speech key or invalid digest")
    report = json.loads(decrypt_snapshot(PREFIX + digest.encode(), NAME))
    if (report["kind"] != "speech-test-only" or report["revision"] != revision
            or report["cases"].keys() != CASES.keys()):
        raise ValueError("Unexpected speech test or source revision")
    lines = ["### Speech diagnostics only - no approval"]
    for case, (text, _) in CASES.items():
        lines.append(f"- {case}: {diagnose(text, report['cases'][case], reader)}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    result = summary(os.environ["REPORT_DIGEST"], os.environ["REPORT_REVISION"], second_reading)
    Path(os.environ["GITHUB_STEP_SUMMARY"]).write_text(result)
