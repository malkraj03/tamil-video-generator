"""Extract allowlisted operational fields. Never print provider messages or media titles."""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path


def describe(root, started, warnings_only=False):
    def read(name):
        try:
            return json.loads((root / name).read_text())
        except (OSError, ValueError):
            return {}
    journal = read("delivery.json")
    pending = journal.get("pending") or journal.get("preparing") or {}
    day = str(pending.get("day", ""))
    parts = ["Release: " + (day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else "unknown")]
    incidents = 0
    receipts = pending.get("receipts", {})
    for dest in ("youtube", "shorts", "instagram"):
        if dest in pending.get("destinations", []):
            receipt = receipts.get(dest)
            parts.append(f"{dest}: " + ("confirmed" if receipt and receipt.get("id") else
                         "manual reconciliation required" if receipt else "pending"))
    for route, p in read("resilience.json").get("providers", {}).items():
        if p.get("last_failure", 0) < started or not re.fullmatch(r"[\w:./-]{1,120}", route):
            continue
        if p.get("reason") not in ("billing", "quota", "rate_limit", "configuration", "transient", "request"):
            continue
        state = p.get("circuit")
        if state not in ("CLOSED", "HALF_OPEN", "OPEN", "BLOCKED"):
            continue
        if warnings_only and not any(len(event) == 3 and event[0] >= started and event[2] in ("OPEN", "BLOCKED")
                                     for event in p.get("history", [])):
            continue
        incidents += 1
        reset = datetime.fromtimestamp(p["next_attempt"], timezone.utc).isoformat() if state == "OPEN" else "unknown"
        parts.append(f"{route}: {p['reason']}, HTTP {int(p.get('status_code') or 0) or 'unknown'}, "
                     f"consecutive failures {int(p.get('consecutive_failures', 0))}, circuit {state}, eligible {reset}")
    return "; ".join(parts)[:3500] if incidents or not warnings_only else ""


if __name__ == "__main__":
    print(describe(Path(os.getenv("AUTOMATION_STATE_DIR", "state")), int(os.environ["AUDIT_RUN_START"]),
                   warnings_only=os.getenv("JOB_STATUS") == "success"))
