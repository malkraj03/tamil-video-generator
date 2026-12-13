"""Persistent slot selection. Callers serialize writes with the delivery concurrency group."""
import json
import os
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from config import STATE_DIR
from daily_state import save

IST = ZoneInfo("Asia/Kolkata")
BUNDLES = {"A": ["instagram", "shorts"], "B": ["youtube"]}
TARGETS = {"instagram": [5, 7], "shorts": [5, 5], "youtube": [2, 2]}


def next_execution(day):
    return datetime.combine(date.fromisoformat(day) + timedelta(days=1), time(15, 30), IST).isoformat()


def inventory(journal):
    counts = {d: 0 for d in TARGETS}
    for entry in journal.get("approved_inventory", {}).values():
        counts[entry["destination"]] += 1
    return counts


def production_order(journal, destinations):
    counts = inventory(journal)
    return sorted(destinations, key=lambda d: (counts[d]/TARGETS[d][0], list(TARGETS).index(d)))


def claim(journal, day, run):
    """An invocation may be delayed across midnight; day is based on its server creation time."""
    if day <= journal.get("last_daily_slot", ""):
        return "done"
    journal["last_daily_slot"] = day
    cycle = journal.get("cycle")
    if cycle and cycle.get("production_status") == "NEEDS_OPERATOR":
        return "done"
    if not cycle and journal.get("completed_day") == day and not journal.get("pending"):
        return "done"
    if not cycle and (journal.get("preparing") or journal.get("pending")):
        return "resume" if journal.get("pending") else "new"  # Drain pre-cycle work without relabeling it.
    if not cycle or cycle["publishing_status"] == "COMPLETE":
        index = cycle["cycle_index"] + 1 if cycle else 0
        slot = cycle["next_bundle"] if cycle else "A"
        cycle = journal["cycle"] = dict(cycle_index=index, current_slot=slot, next_bundle=slot,
            cycle_id=f"slot-{index}-{day}", scheduled_date=day, publishing_status="PENDING",
            completed_platforms=[], pending_platforms=list(BUNDLES[slot]), production_status="QUEUED",
            last_successful_publication=(cycle or {}).get("last_successful_publication"))
    cycle.update(workflow_id=run, daily_run_id=f"{day}:{run}", next_scheduled_execution=next_execution(day),
                 quota_reservation_id=None)
    return "resume" if journal.get("pending") else "new"


def progress(journal, pending):
    cycle = journal.get("cycle")
    if not cycle:
        return
    if set(pending["destinations"]) != set(BUNDLES[cycle["current_slot"]]):
        raise ValueError("Frozen destinations differ from the active cycle")
    receipts = pending["receipts"]
    done = [dest for dest in pending["destinations"] if receipts.get(dest, {}).get("id")]
    cycle.update(completed_platforms=done, pending_platforms=[d for d in pending["destinations"] if d not in done],
                 publishing_status="PARTIAL" if done else "PENDING")


def complete(journal, pending):
    if not journal.get("cycle"):
        return
    progress(journal, pending)
    c = journal["cycle"]
    if c["pending_platforms"]:
        raise ValueError("Cannot advance without every required platform ID")
    c.update(publishing_status="COMPLETE", production_status="APPROVED",
             next_bundle="B" if c["current_slot"] == "A" else "A",
             last_successful_publication=dict(cycle_id=c["cycle_id"], at=datetime.now(IST).isoformat(),
                 ids={d: r["id"] for d, r in pending["receipts"].items()}))


def cli():
    path = STATE_DIR / "delivery.json"
    journal = json.loads(path.read_text()) if path.exists() else {}
    action = sys.argv[1]
    if action == "plan":
        when = datetime.fromisoformat(os.environ["RUN_CREATED_AT"].replace("Z", "+00:00"))
        day = when.astimezone(IST).date().isoformat()
        if os.environ["DRY_RUN"] == "true":
            mode = "new"
            if path.exists():
                path.write_text(json.dumps({k:v for k,v in journal.items() if k not in
                                           ("pending", "preparing", "completed_day", "cycle", "last_daily_slot")}))
        else:
            mode = claim(journal, day, os.environ["GITHUB_RUN_ID"])
            save(path, journal)
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
            print(f"mode={mode}", file=out)
            if mode == "resume":
                p = journal["pending"]
                print(f"run_id={p['run_id']}\nartifact={p['artifact']}", file=out)
            if os.environ["DRY_RUN"] != "true" and mode != "done" and journal.get("cycle"):
                c = journal["cycle"]
                print(f"cycle_id={c['cycle_id']}\nslot={c['current_slot']}", file=out)
                if c.get("work"):
                    print(f"work_run={c['work']['run']}\nwork_name={c['work']['name']}", file=out)
        return
    c = journal.get("cycle")
    if not c:
        return
    if c["workflow_id"] != os.environ["GITHUB_RUN_ID"]:
        raise ValueError("Stale cycle worker")
    if action == "work":
        c["work"] = dict(run=c["workflow_id"], name=os.environ["WORK_NAME"])
    elif action == "report":
        data = STATE_DIR / "budget-production.json"
        jobs = json.loads(data.read_text())["jobs"] if data.exists() else {}
        prefix = os.environ["RESERVATION"] + ":"
        usage = {k[len(prefix):]: {f:j.get(f) for f in ("verified_at", "allocated", "used", "status")}
                 for k,j in jobs.items() if k.startswith(prefix)}
        if usage:
            c["quota_reservation_id"] = prefix[:-1]
        if journal.get("pending"):
            progress(journal, journal["pending"])
        if c["publishing_status"] != "COMPLETE":
            c["production_status"] = (os.getenv("BUDGET_REASON") if os.getenv("ADMITTED") != "true" else
                                      {d:j["status"] for d,j in usage.items()})
            if os.getenv("JOB_RESULT") == "failure" and c.get("last_failure_run") != c["workflow_id"]:
                if not usage or not all(j["status"] == "WAITING_FOR_QUOTA" for j in usage.values()):
                    c["failed_invocations"] = c.get("failed_invocations", 0) + 1
                    c["last_failure_run"] = c["workflow_id"]
                    if c["failed_invocations"] >= 3:
                        c["production_status"] = "NEEDS_OPERATOR"
        report = dict(day=journal["last_daily_slot"], slot=c["current_slot"], cycle=c["cycle_id"],
                      production=c["production_status"], quota=usage, publishing=c["publishing_status"],
                      confirmed=c["completed_platforms"], pending=c["pending_platforms"],
                      recovery=os.getenv("PLAN_MODE"), next_bundle=c["next_bundle"],
                      next_execution=c["next_scheduled_execution"], approved_inventory=inventory(journal),
                      inventory_targets=TARGETS)
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
            print("summary="+json.dumps(report, separators=(",", ":")), file=out)
    else:
        raise ValueError("Unknown cycle action")
    save(path, journal)


if __name__ == "__main__":
    cli()
