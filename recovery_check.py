"""Read-only campaign eligibility check. No model client or generation credentials."""
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from daily_state import decrypt_snapshot
from quota_limits import CREATIVE, STRUCTURED, VOICE, valid_limits


def due(state, observation, sha, project, now):
    c = state.get("campaigns", {}).get(sha)
    if not c or c.get("state") not in {"PREFLIGHTED", "RUNNING", "READY_FOR_REVIEW",
            "WAITING_FOR_PROVIDER", "WAITING_FOR_QUOTA", "PARTIALLY_COMPLETED"}:
        return False
    if c["attempts"] >= 8 or now >= c["created"]+7*86400 or now < max(c["lease_until"], c["next_retry_at"]):
        return False
    zone = ZoneInfo("America/Los_Angeles")
    if not valid_limits(observation):
        return False
    try:
        verified = datetime.fromisoformat(observation["verified_at"])
        if (verified.tzinfo is None or verified.timestamp() > now or
                verified.astimezone(zone).date() != datetime.fromtimestamp(now, zone).date() or
                not project or project != observation["project_id"] or project != state["project_id"] or
                not state["key_sha256"] or observation["key_sha256"] != state["key_sha256"]
                or observation["environment"] != "staging"):
            return False
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return False
    return all(observation["models"][m]["remaining"] > 0 for m in (CREATIVE, STRUCTURED, VOICE))


if __name__ == "__main__":
    ledger = json.loads(decrypt_snapshot(sys.stdin.buffer.read(), "budget-staging.json"))
    if due(ledger, json.loads(os.environ["ZERO_BUDGET_SNAPSHOT"]), os.environ["GITHUB_SHA"],
           os.environ["GEMINI_PROJECT_ID"], time.time()):
        workflow = "generate_video.yml"
        runs = json.loads(subprocess.check_output(["gh", "run", "list", "--workflow", workflow,
            "--limit", "100", "--json", "status,headSha,event"]))
        attempts = sum(r["headSha"] == os.environ["GITHUB_SHA"] and r["event"] == "workflow_dispatch"
                       for r in runs)
        if attempts < 8 and all(r["status"] == "completed" for r in runs):
            subprocess.run(["gh", "workflow", "run", workflow, "--ref", os.environ["GITHUB_REF_NAME"],
                            "-f", "dry_run=true", "-f", "resume_staging=true"], check=True)
