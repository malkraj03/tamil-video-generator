"""Persistent slot selection. Callers serialize writes with the delivery concurrency group."""
import json
import os
import sys
import time as clock
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from config import STATE_DIR
from daily_state import decrypt_snapshot, save

IST = ZoneInfo("Asia/Kolkata")
BUNDLES = {"A": ["instagram", "shorts"], "B": ["youtube"]}
CALENDAR = ("A", "B", "A", None)
TARGETS = {"instagram": [5, 7], "shorts": [5, 5], "youtube": [2, 2]}


def phase():
    value = os.getenv("PRODUCTION_PHASE", "PHASE_1")
    if value not in ("PHASE_1", "PHASE_2", "PHASE_3"):
        raise ValueError("Invalid PRODUCTION_PHASE")
    return value


def flag(name, default=True):
    value = (os.getenv(name) or str(default)).lower()
    if value not in ("true", "false"):
        raise ValueError(f"{name} must be true or false")
    return value == "true"


def enabled_formats():
    pair = flag("ENABLE_SHORTS_REELS")
    legacy_long = flag("ENABLE_YOUTUBE_LONG", False)
    mode = os.getenv("CONTENT_MODE") or ("MIXED" if legacy_long else "SHORT_FORM_ONLY")
    if mode not in ("MIXED", "SHORT_FORM_ONLY"):
        raise ValueError("Unknown CONTENT_MODE")
    # Keep legacy opt-ins gated, but an explicit format switch is independent of cadence.
    legacy_long = phase() == "PHASE_3" and legacy_long and mode == "MIXED"
    formats = {"instagram": flag("ENABLE_INSTAGRAM_REELS", pair),
               "shorts": flag("ENABLE_YOUTUBE_SHORTS", pair),
               "youtube": flag("ENABLE_YOUTUBE_LONG_VIDEO", legacy_long)}
    return [dest for dest in formats if formats[dest]]


def enabled_slots():
    active = set(enabled_formats())
    return [slot for slot, formats in BUNDLES.items() if active.intersection(formats)]


def generation_enabled():
    return all(flag("ENABLE_AUTONOMOUS_" + name) for name in
               ("CONTENT_DISCOVERY", "PRODUCTION", "QUALITY_REVIEW", "SEO"))


def next_slot(current, slots):
    return next((slot for slot in slots if slot != current), slots[0])


def scheduled_time(day):
    return datetime.combine(date.fromisoformat(day), time(15, 30), IST)


def studio_calendar():
    return os.getenv("STUDIO_MODE") == "local" and phase() == "PHASE_3"


def anchor_date(journal, today):
    if journal.get("calendar_anchor"):
        return date.fromisoformat(journal["calendar_anchor"])
    # Migrate the last known bundle without using the number of completed jobs as a clock.
    cycle = journal.get("cycle") or {}
    first = date.fromisoformat(cycle["scheduled_date"]) if cycle.get("scheduled_date") else today
    previous = cycle.get("current_slot") or next(iter(enabled_slots()), "A")
    return first - timedelta(days=CALENDAR.index(previous))


def calendar_slot(anchor, day):
    offset = (day - anchor).days
    return CALENDAR[offset % len(CALENDAR)] if offset >= 0 else None


def next_release(anchor, after, slots):
    for n in range(1, len(CALENDAR)+1):
        day = after + timedelta(days=n)
        slot = calendar_slot(anchor, day)
        if slot in slots:
            return slot, scheduled_time(day.isoformat())
    raise ValueError("No enabled release slot")


def release_window(journal, now):
    """A delayed, frozen production can only resume on its own calendar slot."""
    if not studio_calendar() or not journal.get("calendar_anchor"):
        return True
    now = now.astimezone(IST)
    slot = journal["cycle"]["current_slot"]
    return (slot in enabled_slots() and now >= scheduled_time(now.date().isoformat())
            and calendar_slot(anchor_date(journal, now.date()), now.date()) == slot)


def next_execution(start):
    if phase() == "PHASE_1":
        return start + timedelta(hours=48)
    return scheduled_time((start.date() + timedelta(days=1)).isoformat())


def eligible_at(journal):
    """Respect the previous claim's deadline even across an operator phase change."""
    previous = journal.get("last_production_execution")
    last_day = journal.get("last_daily_slot") or journal.get("completed_day")
    if not previous and not last_day:
        if journal.get("next_eligible_execution"):
            raise ValueError("Missing production start for saved deadline")
        return None
    start = datetime.fromisoformat(previous) if previous else scheduled_time(last_day)
    deadline = datetime.fromisoformat(journal.get("next_eligible_execution", start.isoformat()))
    if start.tzinfo is None or deadline.tzinfo is None:
        raise ValueError("Scheduler timestamps require a UTC offset")
    return max(deadline.astimezone(IST), next_execution(start.astimezone(IST)))


def due(journal, now):
    if now.tzinfo is None:
        raise ValueError("Scheduler clock requires a UTC offset")
    now = now.astimezone(IST)
    day = now.date().isoformat()
    deadline = eligible_at(journal)
    if (journal.keys() <= {"preflight_day"} and os.getenv("STUDIO_DEPLOYMENT") == "cloud"
            and os.getenv("DRY_RUN") == "true" and os.getenv("STUDIO_MANUAL_TRIAL") == "true"):
        return True
    if studio_calendar() and calendar_slot(anchor_date(journal, now.date()), now.date()) not in enabled_slots():
        return False
    return (day > journal.get("last_daily_slot", "") and now >= scheduled_time(day)
            and (deadline is None or now >= deadline))


def check_schedule(journal, now, created, dry):
    """Read-only preflight. Allow setup on the due date just before the exact deadline."""
    deadline = eligible_at(journal)
    if studio_calendar() and calendar_slot(anchor_date(journal, now.date()), now.date()) not in enabled_slots():
        return False
    if deadline and now.date() < deadline.date():
        return False
    if dry:
        return deadline is None or now >= deadline
    if created.date() != now.date() or now.date().isoformat() <= journal.get("last_daily_slot", ""):
        return False
    return now.time() >= time(15, 30) and (not deadline or now + timedelta(minutes=15) >= deadline)


def inventory(journal):
    counts = {d: len(journal.get("queues", {}).get(d, [])) for d in TARGETS}
    for entry in journal.get("approved_inventory", {}).values():
        counts[entry["destination"]] += 1
    return counts


def production_order(journal, destinations):
    counts = inventory(journal)
    receipts = journal.get("publication_log", {})
    last = {d: max((day for day, ids in receipts.items() if d in ids), default="") for d in destinations}
    return sorted(destinations, key=lambda d: (counts[d]/TARGETS[d][0], last[d], list(TARGETS).index(d)))


def claim(journal, day, run, *, now=None):
    """Claim once before production, including retries of a still-open cycle."""
    now = now or scheduled_time(day)
    if day != now.astimezone(IST).date().isoformat() or not due(journal, now):
        return "done"
    now = now.astimezone(IST)
    slots = enabled_slots()
    cycle = journal.get("cycle")
    last_index = max(journal.get("last_cycle_index", -1), cycle["cycle_index"] if cycle else -1)
    active = set(enabled_formats())
    unfinished = journal.get("pending") or journal.get("preparing")
    required = set(unfinished.get("destinations", TARGETS)) if unfinished else set()
    if cycle and cycle["publishing_status"] != "COMPLETE" and not cycle.get("inventory_mode"):
        required.update(cycle.get("destinations", BUNDLES[cycle["current_slot"]]))
    if required - active:
        # Move the entire transaction, including receipts and work pointers, never just its slot.
        paused = journal.setdefault("paused_jobs", [])
        paused.append(dict(status="PAUSED_BY_FEATURE_FLAG", destinations=sorted(required),
                           state={k: journal.pop(k) for k in ("cycle", "preparing", "pending") if k in journal}))
        cycle = None
    if not slots:
        return "done"
    if cycle and cycle.get("inventory_mode") and cycle["publishing_status"] != "COMPLETE":
        # Queue heads own their artifacts and uncertain receipts across flag changes.
        disabled = set(cycle["pending_platforms"]) - active
        if disabled:
            for dest in disabled:
                journal.setdefault("stock_status", {})[dest] = "PAUSED_BY_FEATURE_FLAG"
            if set(cycle["pending_platforms"]) <= disabled:
                journal.setdefault("paused_inventory", []).append(journal.pop("cycle"))
                cycle = None
            else:
                cycle["destinations"] = [d for d in cycle["destinations"] if d not in disabled]
    if not journal.get("pending") and not journal.get("preparing") and (
            not cycle or cycle["publishing_status"] == "COMPLETE"):
        for job in journal.get("paused_jobs", []):
            if set(job["destinations"]) <= active:
                journal.pop("cycle", None)
                journal.update(job["state"])
                journal["paused_jobs"].remove(job)
                cycle = journal.get("cycle")
                break
    if cycle and cycle.get("production_status") == "NEEDS_OPERATOR":
        return "done"
    if not cycle and journal.get("completed_day") == day and not journal.get("pending"):
        return "done"
    deadline = next_execution(now)
    if studio_calendar():
        anchor = anchor_date(journal, now.date())
        journal["calendar_anchor"] = anchor.isoformat()
        _, deadline = next_release(anchor, now.date(), slots)
    journal.update(last_daily_slot=day, last_production_execution=now.isoformat(),
                   next_eligible_execution=deadline.isoformat(), production_phase=phase())
    if not cycle and (journal.get("preparing") or journal.get("pending")):
        return "resume" if journal.get("pending") else "new"  # Drain pre-cycle work without relabeling it.
    if not cycle or cycle["publishing_status"] == "COMPLETE":
        index = last_index + 1
        journal["last_cycle_index"] = index
        slot = (calendar_slot(anchor, now.date()) if studio_calendar()
                else next_slot(cycle["current_slot"] if cycle else None, slots))
        destinations = [d for d in BUNDLES[slot] if d in active]
        cycle = journal["cycle"] = dict(cycle_index=index, current_slot=slot, next_bundle=slot,
            cycle_id=f"slot-{index}-{day}", scheduled_date=day, publishing_status="PENDING",
            completed_platforms=[], pending_platforms=destinations, destinations=destinations, production_status="QUEUED",
            last_successful_publication=(cycle or {}).get("last_successful_publication"))
    if cycle.get("inventory_mode"):
        # Older journals persisted the per-platform receipt before the aggregate report.
        receipts = cycle.setdefault("receipts", {})
        receipts.update(journal.get("publication_log", {}).get(cycle["scheduled_date"], {}))
        cycle["completed_platforms"] = [d for d in cycle["destinations"] if receipts.get(d, {}).get("id")]
        cycle["pending_platforms"] = [d for d in cycle["destinations"] if d not in cycle["completed_platforms"]]
    cycle.update(workflow_id=run, daily_run_id=f"{day}:{run}", next_scheduled_execution=journal["next_eligible_execution"],
                 quota_reservation_id=None)
    return "resume" if journal.get("pending") else "new"


def progress(journal, pending):
    cycle = journal.get("cycle")
    if not cycle:
        return
    if set(pending["destinations"]) != set(cycle.get("destinations", BUNDLES[cycle["current_slot"]])):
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
             next_bundle=next_slot(c["current_slot"], enabled_slots()),
             last_successful_publication=dict(cycle_id=c["cycle_id"], at=datetime.now(IST).isoformat(),
                 ids={d: r["id"] for d, r in pending["receipts"].items()}))
    if studio_calendar() and journal.get("calendar_anchor"):
        day = date.fromisoformat(journal["last_daily_slot"])
        slot, when = next_release(anchor_date(journal, day), day, enabled_slots())
        c.update(next_bundle=slot, next_scheduled_execution=when.isoformat())
        journal["next_eligible_execution"] = when.isoformat()


def cli():
    path = STATE_DIR / "delivery.json"
    action = sys.argv[1]
    if action == "check":
        encrypted = sys.stdin.buffer.read()
        journal = json.loads(decrypt_snapshot(encrypted, "delivery.json")) if encrypted else {}
        created = datetime.fromisoformat(os.environ["RUN_CREATED_AT"].replace("Z", "+00:00")).astimezone(IST)
        ready = check_schedule(journal, datetime.now(IST), created, os.environ["DRY_RUN"] == "true")
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
            print("ready=" + str(ready).lower(), file=out)
            if not ready:
                deadline = eligible_at(journal)
                print(f"summary=No production due. Next eligible: {deadline or '15:30 IST'}.", file=out)
        return
    journal = json.loads(path.read_text()) if path.exists() else {}
    if action == "plan":
        when = datetime.fromisoformat(os.environ["RUN_CREATED_AT"].replace("Z", "+00:00"))
        day = when.astimezone(IST).date().isoformat()
        print("Requested formats:", ", ".join(enabled_formats()) or "none",
              "| Phase:", phase(), "| Dry run:", os.environ["DRY_RUN"])
        if os.environ["DRY_RUN"] == "true":
            ready = check_schedule(journal, datetime.now(IST), when.astimezone(IST), True)
            mode = "new" if ready and enabled_slots() else "done"
            if mode == "new" and path.exists():
                path.write_text(json.dumps({k:v for k,v in journal.items() if k not in
                                           ("pending", "preparing", "completed_day", "cycle", "last_daily_slot")}))
        else:
            now = datetime.now(IST)
            deadline = eligible_at(journal)
            # Actions start jitter must neither shorten 48 hours nor cost a whole extra day.
            if deadline and now < deadline <= now + timedelta(minutes=15):
                clock.sleep((deadline - now).total_seconds())
                now = datetime.now(IST)
            if day != now.date().isoformat() or not due(journal, now):
                with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
                    print("mode=done", file=out)
                return
            if "youtube" in enabled_formats():
                from production_budget import documentary_ready
                if not documentary_ready():
                    print("::warning::Documentary readiness not confirmed; retaining short-form schedule")
                    os.environ["ENABLE_YOUTUBE_LONG_VIDEO"] = "false"
                    with open(os.environ["GITHUB_ENV"], "a") as env:
                        print("ENABLE_YOUTUBE_LONG_VIDEO=false", file=env)
            if enabled_formats():
                # Authorization is read-only; a missing proof must not start the 48-hour clock.
                from production_budget import action_plan
                action_plan("resume", [])
            if os.getenv("STAGING_CAMPAIGN") == "true" and (
                    journal.get("preparing") or any(journal.get("queues", {}).values())
                    or journal.get("paused_jobs") or journal.get("paused_inventory")
                    or (journal.get("cycle", {}).get("inventory_mode")
                        and journal["cycle"]["publishing_status"] != "COMPLETE")):
                raise ValueError("Reconcile outstanding inventory before exact-media promotion")
            mode = claim(journal, day, os.environ["GITHUB_RUN_ID"], now=now)
            if os.getenv("STAGING_CAMPAIGN") == "true" and mode != "done":
                from campaign import check_remaining
                check_remaining(journal, journal["cycle"]["destinations"])
            if (os.getenv("STAGING_CAMPAIGN") != "true" and mode == "new" and not journal.get("preparing")
                    and journal.get("cycle", {}).get("current_slot") == "A"):
                mode = "inventory"
                journal["cycle"]["inventory_mode"] = True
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
        ledger = json.loads(data.read_text()) if data.exists() else {}
        jobs = ledger.get("jobs", {})
        prefix = os.environ["RESERVATION"] + ("-" if c.get("inventory_mode") else ":")
        usage = {k[len(prefix):]: {f:j.get(f) for f in ("verified_at", "allocated", "used", "status")}
                 for k,j in jobs.items() if k.startswith(prefix)}
        if usage:
            c["quota_reservation_id"] = prefix[:-1]
            c.setdefault("quota_by_execution", {})[c["daily_run_id"]] = usage
        if journal.get("pending"):
            progress(journal, journal["pending"])
        if c["publishing_status"] != "COMPLETE" and not c.get("inventory_mode"):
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
                      inventory_targets=TARGETS, paused_jobs=len(journal.get("paused_jobs", [])),
                      stock_status=journal.get("stock_status", {}),
                      capacity_before_last_admission=ledger.get("capacity", {}) if usage else {})
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
            print("summary="+json.dumps(report, separators=(",", ":")), file=out)
    else:
        raise ValueError("Unknown cycle action")
    save(path, journal)


if __name__ == "__main__":
    cli()
