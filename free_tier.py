"""Quality policy for stages using the zero-budget project."""
import os
import time

from production_budget import (CREATIVE, STRUCTURED, STRUCTURED_TASKS, VOICE, charge, ledger,
                               snapshot, worker, zero_mode)


# A backup environment variable is not evidence of creative parity.
APPROVED_ROUTES = {
    **{task: (STRUCTURED,) for task in STRUCTURED_TASKS},
    **{task: (CREATIVE,) for task in ("text", "story_script", "story_outline", "av_review", "seo_review")},
    "speech": (VOICE,),
}
# A second route must also have a reviewed benchmark and a reserved model envelope.
# Keys are (task, model); values identify the reviewed quality comparison.
BENCHMARKS = {}


def enabled():
    return zero_mode()


def routes(task, primary, backups):
    if not enabled():
        return [primary, *(backups or [])]
    # Unknown tasks are creative by default. No smaller model has earned creative parity.
    first, *alternates = APPROVED_ROUTES.get(task, (CREATIVE,))
    candidates = [m for m in alternates if m in (backups or []) and BENCHMARKS.get((task, m))]
    if not candidates:
        return [first]
    now = time.time()
    observation = snapshot(now)
    with ledger() as state:
        job = state["jobs"].get(f"{worker()}:{os.getenv('PRODUCTION_FORMAT', '')}", {})
        if (job.get("lease_until", 0) <= now or state.get("key_sha256") != observation["key_sha256"]
                or state.get("project_id") != observation.get("project_id")):
            return [first]
        return [first, *(m for m in candidates if m in observation["models"]
                         and observation["models"][m]["free"] is True
                         and job.get("reserved", {}).get(m, 0) > 0)]


def reserve(model, tokens=None):
    if enabled():
        charge(model, tokens)
