"""Serial Actions worker. The encrypted journal owns FIFO order, not the artifact store."""
import base64
import json
import logging
import os
import shutil
import subprocess
import sys
from contextlib import contextmanager
from datetime import date, timedelta

import config
import daily_cycle as cycle
import daily_delivery as delivery
import production_budget as budget
from daily_state import save
from instagram_story_engine import InstagramStoryEngine
from publish_prepared import _fingerprint, _publish_once
from resilience import Manager, RejectedOutput, RoutesExhausted

ROLES = {"instagram": "vertical", "shorts": "short"}


def active_destinations(journal, *, replenish=False):
    # A legacy mixed release can contain an uncertain upload for an enabled channel.
    # Never replace that release with a second copy of the same episode.
    parked = {d for job in journal.get("paused_jobs", []) for d in job["destinations"]}
    current = journal["cycle"]
    pending = set(current["destinations"])
    if not replenish:
        pending.difference_update(current.get("completed_platforms", []))
    return [d for d in cycle.enabled_formats() if d in ROLES and d in pending and d not in parked]


@contextmanager
def bundle(folder):
    previous = delivery.BUNDLE
    delivery.BUNDLE = folder
    try:
        yield
    finally:
        delivery.BUNDLE = previous


def next_story(journal):
    """Preview the next approved handoff without inventing a publication receipt."""
    if journal.get("story_draft"):
        return journal["story_draft"]
    state = delivery.read(config.INSTAGRAM_SERIES_FILE) if config.INSTAGRAM_SERIES_FILE.exists() else {}
    for entry in journal["queues"]["instagram"]:
        if entry.get("season"):
            state = dict(entry["season"])
        if (state.get("series_id"), state.get("next_part_index", 0) + 1) != (entry["series_id"], entry["part"]):
            raise ValueError("Discontinuous approved episode queue")
        state.pop("pending_episode", None)
        state["next_part_index"] = entry["part"]
        state["continuity_state"] = entry["handoff"]
        state["approved_handoffs"] = [*state.get("approved_handoffs", []), entry["handoff"]]
    return state


def remember_cast(journal, folder, entry):
    episode = delivery.read(folder / "story-production.json")
    refs = journal.setdefault("portraits", {}).setdefault(entry["series_id"], {})
    for scene in episode["scenes"]:
        name = scene.get("portrait_of")
        if not name or name in refs or name not in episode["series_bible"]["cast"]:
            continue
        at = scene["start_seconds"] + scene["rendered_duration_seconds"] / 2
        frame = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", str(at),
            "-i", str(folder / "vertical.mp4"), "-frames:v", "1", "-vf", "scale=360:-2",
            "-f", "image2pipe", "-c:v", "mjpeg", "-"], timeout=45)
        if not frame:
            raise ValueError("Missing approved portrait frame")
        refs[name] = base64.b64encode(frame).decode("ascii")


def render_one(journal, dest, folder):
    role = ROLES[dest]
    plan = dict(day=journal["last_daily_slot"], brand_version=2, render_review_version=1,
                seo_version=1, destinations=[dest], errors=[])
    if dest == "instagram":
        draft = folder / "draft.json"
        state = next_story(journal)
        if state:
            draft.write_text(json.dumps(state))
        try:
            plan[role] = delivery.story(draft, journal)
        finally:
            if draft.exists():
                journal["story_draft"] = delivery.read(draft)
        state = journal["story_draft"]
        episode = state["pending_episode"]
        part = episode["part_number"]
        if part != state["next_part_index"] + 1 or not episode.get("continuity_state"):
            raise ValueError("Missing episode handoff")
        extra = dict(series_id=state["series_id"], part=part, handoff=episode["continuity_state"],
                     casting=state["casting"])
        if part == 1:
            extra["season"] = {k: v for k, v in state.items() if k != "pending_episode"}
    else:
        offset = len(journal["queues"][dest]) + int(dest in journal.get("publication_log", {}).get(plan["day"], {}))
        release = date.fromisoformat(plan["day"]) + timedelta(days=offset)
        plan[role] = delivery.facts_short(release.isoformat(), journal)
        script = delivery.read(folder / "short-production.json")
        topic = " ".join(script["topic"].casefold().split())
        if topic in journal.get("short_topics", []):
            raise ValueError("Duplicate Short topic")
        extra = dict(topic=topic, category=script["category"])
        if script["category"] == "Trending Topics":
            extra["expires"] = (min(date.fromisoformat(script[k]) for k in ("event_date", "publication_date"))
                                + timedelta(days=7)).isoformat()
            if release.isoformat() > extra["expires"]:
                raise ValueError("Time-sensitive Short expires before release")
    digest = delivery.approved_hash(plan, role)
    if digest in journal.get("media_history", []):
        raise ValueError("Duplicate approved media")
    path = folder / "plan.json"
    path.write_text(json.dumps(plan, ensure_ascii=False))
    return dict(folder=folder.name, sha256=digest, plan_hash=_fingerprint(path),
                opening=plan[role]["seo_opening"], receipts={}, **extra)


def build(journal, phase, root):
    if phase == "refill" and cycle.phase() == "PHASE_1":
        return
    queues = journal.setdefault("queues", {})
    active = active_destinations(journal, replenish=phase == "refill")
    for dest in ROLES:
        queues.setdefault(dest, [])
    status = journal.setdefault("stock_status", {})
    failures = journal.setdefault("review_failures", {})
    if phase == "fill":
        status.clear()
        for dest in set(journal["cycle"]["pending_platforms"]) - set(active):
            status[dest] = "PAUSED_BY_FEATURE_FLAG"
        for dest in active:
            if failures.get(dest, 0) >= 3:
                status[dest] = "NEEDS_OPERATOR"
    blocked = {d for d in active if status.get(d) in (
        "WAITING_FOR_QUOTA", "WAITING_FOR_PROVIDER", "REQUIRES_REVIEW", "NEEDS_OPERATOR")}
    created = False
    # First pass only fills empty queues. Replenishment never precedes a stocked release.
    limit = 12 if phase == "refill" else 1
    for index in range(limit):
        eligible = [d for d in active if d not in blocked and
                    len(queues[d]) < (cycle.TARGETS[d][1] if phase == "refill" else 1)]
        if not eligible:
            break
        dest = cycle.production_order(journal, eligible)[0]
        os.environ["BUDGET_WORKER_ID"] = f"{os.environ['DELIVERY_ARTIFACT']}-{phase}-{index}"
        os.environ["PRODUCTION_FORMAT"] = dest
        reserved = False
        try:
            if not budget.action_plan("new", [dest]):
                raise budget.BudgetHold("No capacity")
            reserved = True
            folder = root.parent / (phase + "-work") / f"{dest}-{index}"
            folder.mkdir(parents=True)
            with bundle(folder):
                entry = render_one(journal, dest, folder)
            if dest == "instagram":
                remember_cast(journal, folder, entry)
            root.mkdir(exist_ok=True)
            folder.rename(root / folder.name)
            queues[dest].append(entry)
            created = True
            journal.setdefault("media_history", []).append(entry["sha256"])
            journal.setdefault("queued_openings", {}).setdefault(ROLES[dest], []).append(entry["opening"])
            if dest == "instagram":
                journal.pop("story_draft", None)
            else:
                journal.pop("short_draft", None)
                journal["last_short_category"] = entry["category"]
                journal.setdefault("short_topics", []).append(entry["topic"])
            failures[dest] = 0
            status[dest] = "APPROVED"
        except Exception as exc:
            blocked.add(dest)
            status[dest] = budget.failure_status(exc)
            if status[dest] == "REQUIRES_REVIEW":
                failures[dest] = failures.get(dest, 0) + 1
            reason = str(exc) if isinstance(exc, (RejectedOutput, RoutesExhausted)) else type(exc).__name__
            logging.warning("%s: %s (%s)", dest, status[dest], reason)
        finally:
            if reserved:
                budget.finish(dest, status[dest])
    # Do not checkpoint pointers until Actions confirms the immutable artifact upload.
    manifest = root.with_suffix(".json")
    manifest.write_text(json.dumps(journal))
    if created:
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print("created=true", file=out)


def commit(root, name):
    journal = delivery.read(root.with_suffix(".json"))
    for queue in journal["queues"].values():
        for entry in queue:
            if "artifact" not in entry:
                entry.update(artifact=name, run=os.environ["GITHUB_RUN_ID"], batch=root.name)
    save(delivery.JOURNAL, journal)


def verify(entry, folder, dest):
    if _fingerprint(folder / "plan.json") != entry["plan_hash"]:
        raise ValueError("Inventory plan changed")
    plan = delivery.read(folder / "plan.json")
    with bundle(folder):
        if (plan["destinations"] != [dest] or plan["errors"] or
                (plan["brand_version"], plan["render_review_version"], plan["seo_version"]) != (2, 1, 1) or
                delivery.approved_hash(plan, ROLES[dest]) != entry["sha256"]):
            raise ValueError("Inventory approval mismatch")
    return plan


def select(journal):
    budget.action_plan("resume", [])
    if not cycle.flag("ENABLE_AUTONOMOUS_PUBLISHING"):
        return
    for dest, role in ROLES.items():
        queue = journal.get("queues", {}).get(dest, [])
        if dest not in active_destinations(journal) or not queue:
            continue
        entry = queue[0]
        try:
            if entry.get("expires", "9999") < journal["last_daily_slot"] and not entry["receipts"]:
                journal.setdefault("expired_shorts", []).append(queue.pop(0))
                journal["stock_status"][dest] = "STALE_RESEARCH"
                continue
            if entry["run"] == os.environ["GITHUB_RUN_ID"]:
                root = config.TEMP_DIR / entry.get("batch", "fill")
            else:
                root = config.TEMP_DIR / ("restore-" + dest)
                subprocess.run(["gh", "run", "download", entry["run"], "--name", entry["artifact"],
                                "--dir", str(root)], check=True, timeout=600)
            folder = root / entry["folder"]
            verify(entry, folder, dest)
            target = config.TEMP_DIR / ("ready-" + dest)
            shutil.copytree(folder, target)
            if dest == "instagram":
                delivery.BUNDLE.mkdir(exist_ok=True)
                for path in target.iterdir():
                    if path.name == "plan.json" or path.name.startswith("vertical."):
                        shutil.copyfile(path, delivery.BUNDLE / path.name)
        except Exception as exc:
            journal["stock_status"][dest] = "RESTORE_FAILED"
            logging.error("%s: inventory recovery failed (%s)", dest, type(exc).__name__)
    save(delivery.JOURNAL, journal)


def publish_one(journal, dest, folder):
    if os.getenv("STAGING_CAMPAIGN") == "true" or (
            os.getenv("DRY_RUN") == "true" and os.getenv("GITHUB_ACTIONS") == "true"):
        raise budget.BudgetHold("Only campaign-authorized exact media may be published")
    queue = journal["queues"][dest]
    entry = queue[0]
    role = ROLES[dest]
    item = verify(entry, folder, dest)[role]
    path = folder / (role + ".mp4")
    receipts = entry["receipts"]
    Manager().guard("instagram_publishing" if dest == "instagram" else "youtube_publishing")
    if dest == "instagram":
        engine = InstagramStoryEngine()
        state = engine.load_state() or {}
        if entry.get("season") and state.get("series_id") != entry["series_id"]:
            if state and engine.remaining_parts(state):
                raise ValueError("Cannot skip an unfinished season")
            state = entry["season"]
        if state.get("series_id") != entry["series_id"]:
            raise ValueError("Unexpected season")
        if state["next_part_index"] + 1 != entry["part"] and not (
                receipts.get(dest, {}).get("id") and state.get("published")
                and state["published"][-1]["media_id"] == receipts[dest]["id"]):
            raise ValueError("Episode out of order")
        if state.setdefault("casting", entry["casting"]) != entry["casting"]:
            raise ValueError("Season casting changed after approval")
        if not receipts.get(dest, {}).get("id"):
            if receipts.get(dest):
                raise RuntimeError("Reconcile uncertain Reel before retrying")

            def remember():
                receipts[dest] = dict(status="publishing", sha256=entry["sha256"])
                save(delivery.JOURNAL, journal)

            media = delivery.send_reel(path, item["instagram_caption"], remember,
                                       cover_offset_ms=item["cover_offset_ms"])
            if not media:
                raise RuntimeError("Missing Instagram receipt")
            receipts[dest] = dict(id=media, sha256=entry["sha256"])
            save(delivery.JOURNAL, journal)
        if state["next_part_index"] < entry["part"]:
            episode = dict(series_id=entry["series_id"], part_number=entry["part"],
                           part_title=item["title"], continuity_state=entry["handoff"])
            engine.mark_part_complete(state, episode, path.name, receipts[dest]["id"])
    else:
        if not receipts.get(dest, {}).get("id"):
            yt = delivery.YouTubeUploader()
            if not yt.youtube:
                raise RuntimeError("YouTube authentication unavailable")
            video_id = _publish_once(delivery.JOURNAL, receipts, dest, path,
                          lambda: yt.upload_video(str(path), item["title"], item["description"], item["tags"],
                                                  category_id=item["category_id"], privacy_status="public"),
                          persist=lambda *_: save(delivery.JOURNAL, journal))
            if item.get("thumbnail_sha256"):
                receipts[dest]["thumbnail_set"] = bool(yt.set_thumbnail(video_id, str(folder / "short.cover.jpg")))
                save(delivery.JOURNAL, journal)
    journal.setdefault("publication_log", {}).setdefault(journal["last_daily_slot"], {})[dest] = receipts[dest]
    c = journal["cycle"]
    c.setdefault("receipts", {})[dest] = receipts[dest]
    journal.setdefault("last_completed", {})[dest] = dict(
        cycle_id=c["cycle_id"], day=journal["last_daily_slot"], publication_id=receipts[dest]["id"],
        sha256=entry["sha256"], quality="APPROVED", artifact=entry["artifact"], run=entry["run"],
        folder=entry["folder"], part=entry.get("part"), series_id=entry.get("series_id"), topic=entry.get("topic"))
    cycle.progress(journal, c)
    history = journal.setdefault("seo_openings", {})
    history[role] = [*history.get(role, []), entry["opening"]][-30:]
    queue.pop(0)
    journal["queued_openings"][role] = [e["opening"] for e in queue]
    save(delivery.JOURNAL, journal)


def publish(journal):
    budget.action_plan("resume", [])
    if not cycle.flag("ENABLE_AUTONOMOUS_PUBLISHING"):
        return
    c = journal["cycle"]
    failures = []
    for dest in c["destinations"]:
        folder = config.TEMP_DIR / ("ready-" + dest)
        if dest not in active_destinations(journal):
            continue
        if not folder.exists():
            if journal.get("queues", {}).get(dest):
                failures.append(dest)
            continue
        try:
            publish_one(journal, dest, folder)
        except Exception as exc:
            failures.append(dest)
            logging.error("%s publication held (%s)", dest, type(exc).__name__)
    c.setdefault("receipts", {})
    cycle.progress(journal, c)
    c.update(production_status=journal.get("stock_status", {}), failed_destinations=failures)
    if not c["pending_platforms"]:
        cycle.complete(journal, c)
    save(delivery.JOURNAL, journal)
    if failures:
        raise RuntimeError("Incomplete destinations: " + ", ".join(failures))


def main():
    journal = delivery.read(delivery.JOURNAL)
    if (not budget.zero_mode() or os.getenv("COST_MODE") != "ZERO_BUDGET"
            or any(os.getenv(key, "false") != "false" for key in budget.PAID_SWITCHES)
            or os.getenv("DRY_RUN") != "false" or
            not journal["cycle"].get("inventory_mode") or
            journal["cycle"]["workflow_id"] != os.environ["GITHUB_RUN_ID"] or
            journal["cycle"]["cycle_id"] != os.environ["PRODUCTION_CYCLE_ID"]):
        raise RuntimeError("No current short-form production claim")
    action = sys.argv[1]
    if action in ("fill", "second", "refill"):
        build(journal, action, config.TEMP_DIR / action)
    elif action == "commit":
        commit(config.TEMP_DIR / sys.argv[2], os.environ["DELIVERY_ARTIFACT"] + "-" + sys.argv[2])
    elif action == "select":
        select(journal)
    elif action == "publish":
        publish(journal)


if __name__ == "__main__":
    main()
