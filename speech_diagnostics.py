"""Read a private speech report without exporting audio or recognized text."""
import base64
import hashlib
import json
import os
import re
from difflib import SequenceMatcher
from pathlib import Path

from checkpoint_storage import PREFIX
from daily_state import decrypt_snapshot
from speech_rehearsal import CASES, NAME
from speech_verification import tokens


def diagnose(expected, item):
    raw = base64.b64decode(item["wav"], validate=True)
    if hashlib.sha256(raw).hexdigest() != item["sha256"]:
        raise ValueError("Audio digest mismatch")
    left, right = tokens(expected), tokens(item["transcript"])
    issues = []
    if not right:
        issues.append("empty transcript")
    elif left != right:
        edits = SequenceMatcher(None, left, right, autojunk=False).get_opcodes()
        first = next(i for op, i, _, _, _ in edits if op != "equal")
        issues.append(f"transcript mismatch at token {first + 1}")
        if [t for t in left if t.isdecimal()] != [t for t in right if t.isdecimal()]:
            issues.append("number mismatch")
        if [t for t in left if t.isalpha() and t.isascii()] != [t for t in right if t.isalpha() and t.isascii()]:
            issues.append("English token mismatch")
    if item["peak"] == 0:
        issues.append("silence")
    elif item["peak"] >= 32767:
        issues.append("peak at PCM limit")
    # The original report retained only the aggregate verdict, not the cue timestamps.
    if not item["matched"] and not issues:
        issues.append("timing check failed (inferred)")
    return "; ".join(issues) or "no mismatch detected"


def summary(digest, revision):
    if not os.getenv("STATE_ENCRYPTION_KEY") or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Missing speech key or invalid digest")
    report = json.loads(decrypt_snapshot(PREFIX + digest.encode(), NAME))
    if (report["kind"] != "speech-test-only" or report["revision"] != revision
            or report["cases"].keys() != CASES.keys()):
        raise ValueError("Unexpected speech test or source revision")
    lines = ["### Speech diagnostics only - no approval"]
    for case, (text, _) in CASES.items():
        lines.append(f"- {case}: {diagnose(text, report['cases'][case])}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    result = summary(os.environ["REPORT_DIGEST"], os.environ["REPORT_REVISION"])
    Path(os.environ["GITHUB_STEP_SUMMARY"]).write_text(result)
