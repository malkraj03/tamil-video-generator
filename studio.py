"""Single-writer, persistent local studio. The validated manifest, not a pilot, binds publication."""
import json
import os
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

import account_check
import cinematic
import config
import content_strategy as strategy
import daily_cycle
import daily_delivery as delivery
import fact_short
import studio_ai
from daily_state import save
from audience_quality import explainer_fixes, require_report
from editorial_review import CRITERIA, check_short_sources, verify_facts
from render_review import check_encoding, validate_subtitles, verify_observations
from resilience import Manager, RejectedOutput, WaitingForProvider
from screenplay_engine import dialogue_text, verify_narration
from seo_package import CRITERIA as SEO_CRITERIA
from speech_verification import spoken_tokens
from studio_feedback import collect


SHEETS = {"vertical": "story-production.json", "short": "short-production.json",
          "long": "documentary-production.json"}


def qualify():
    if (not studio_ai.active() or os.getenv("DRY_RUN") not in ("true", "false")
            or not daily_cycle.generation_enabled() or os.getenv("TTS_PROVIDER") != "local"
            or os.getenv("COST_MODE") != "ZERO_BUDGET" or os.getenv("STAGING_CAMPAIGN") == "true"
            or any(v.lower() == "true" for k, v in os.environ.items() if k.startswith("ALLOW_PAID_"))):
        raise ValueError("Invalid studio configuration")
    if os.environ["DRY_RUN"] == "false" and os.getenv("ENABLE_AUTONOMOUS_PUBLISHING") != "true":
        raise ValueError("Live studio disabled")
    if not os.environ.get("STUDIO_HOME") or not Path(os.environ["STUDIO_HOME"]).is_absolute():
        raise ValueError("Persistent studio volume required")
    Manager().guard()
    return studio_ai.identity(studio_ai.policy())


def make_vertical(day, role, journal):
    if role == "vertical":
        path, script = fact_short.studio_vertical(day, role, journal)
        (delivery.BUNDLE / SHEETS[role]).write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")
        return delivery.pack(path, role, script["part_title"], script["caption"], keywords=script["hashtags"],
                             production=script, journal=journal, content_type="explainer Reel")
    if role == "short":
        return delivery.facts_short(day, journal=journal)
    raise ValueError("Unknown vertical destination")


def verify_preview(production, role, day):
    profile = {"vertical": fact_short.REEL, "short": fact_short.COMEDY}[role]
    scenes = production["FINAL_APPROVED_SCENE_PLAN"]
    if (production.get("profile") != profile or production.get("series_id")
            or production.get("scenes") != scenes):
        raise RejectedOutput("Wrong destination format or changed scene plan")
    fact_short.validate_sheet(production, production, datetime.fromisoformat(day).date(), profile=profile)
    if role == "short" and (production["evidence"] or production["sources"]):
        raise RejectedOutput("Comedy cannot be packaged as sourced reporting")


def verify_vertical(production, role, day, item):
    scenes = production["FINAL_APPROVED_SCENE_PLAN"]
    if role == "vertical":
        if item.get("series_id") or item.get("content_type") != "explainer Reel":
            raise RejectedOutput("Expected a standalone educational Reel")
        verify_preview(production, role, day)
        verify_facts(scenes, production["evidence"], [s["evidence_ids"] for s in scenes])
        return
    if production.get("profile") or production.get("scenes") != scenes:
        raise RejectedOutput("Wrong destination format or changed scene plan")
    if role == "short":
        if production.get("series_id"):
            raise RejectedOutput("Short cannot advance a series")
        fact_short.validate_sheet(production, production, datetime.fromisoformat(day).date())
        fact_short.require_visual_callback(scenes, "facts")
        check_short_sources(scenes, production["evidence"], production["sources"])
        verify_facts(scenes, production["evidence"], [s["evidence_ids"] for s in scenes])
        return
    raise ValueError("Unknown vertical destination")


def verify(plan, role):
    master = delivery.BUNDLE / (role + ".mp4")
    sheet = delivery.BUNDLE / SHEETS[role]
    item = plan[role]
    if (item["production_sha256"] != studio_ai.file_digest(sheet)
            or set(item["sidecars"]) != {"en.srt", "ta.srt", "review.json"}
            or not item["seo_sha256"]):
        raise ValueError("Production artifacts changed")
    if role == "long" and item["thumbnail_sha256"] != studio_ai.file_digest(delivery.BUNDLE / "thumbnail.jpg"):
        raise ValueError("Thumbnail changed")
    production = delivery.read(sheet)
    seo = delivery.read(delivery.BUNDLE / (role + ".seo.json"))["seo_quality_score"]
    if set(seo) != set(SEO_CRITERIA) or not all(
            type(x) in (float, int) and config.SEO_MIN_SCORE <= x <= 10 for x in seo.values()):
        raise ValueError("Missing publishing copy approval")
    footage = production.get("footage")
    if not footage or not all(f.get("source") and f.get("license") and f.get("sha256") for f in footage):
        raise ValueError("Incomplete footage provenance")
    if production.get("narrator_slot") != studio_ai.explainer_voice():
        raise RejectedOutput("Scheduled narrator differs from the studio policy")
    cinematic.verify_explainer(production)
    scores = production["QUALITY_SCORECARD"]
    receipt = production if role == "long" else production.get("editorial_review", {})
    report = require_report(receipt, production["FINAL_APPROVED_SCENE_PLAN"], True)
    if len(production["FINAL_APPROVED_SCENE_PLAN"]) < 5 or not report.get("arc"):
        raise RejectedOutput("Scheduled explainer needs a reviewed discovery and follow-up demonstration")
    if report["band"] != "excellent" or explainer_fixes(production["FINAL_APPROVED_SCENE_PLAN"]):
        raise RejectedOutput("Scheduled explainer needs a concrete opening and at least 90/100")
    if scores != receipt["QUALITY_SCORECARD"]:
        raise ValueError("Editorial scores changed after approval")
    if set(scores) != set(CRITERIA) or not all(
            type(x) in (int, float) and config.EDITORIAL_MIN_SCORE <= x <= 10 for x in scores.values()):
        raise ValueError("Missing director approval")
    verify_narration(production["FINAL_APPROVED_SCRIPT"], production["FINAL_APPROVED_SCENE_PLAN"],
                     documentary=role == "long")
    if role in ("vertical", "short"):
        verify_vertical(production, role, plan["day"], item)
    elif not production["topic"].get("evidence") or len(production["FINAL_METADATA"]["chapters"]) < 2:
        raise ValueError("Incomplete documentary evidence or chapter arc")
    else:
        verify_facts(production["FINAL_APPROVED_SCENE_PLAN"], production["topic"]["evidence"],
                     production.get("scene_citations"))
    delivery.approved_hash(plan, role)
    delivery.validate(master, role != "long")
    validate_subtitles(master, production["FINAL_APPROVED_SCENE_PLAN"], story=False)
    duration = check_encoding(master, role)
    report = delivery.read(delivery.BUNDLE / f"{role}.review.json")
    script = dialogue_text(production["FINAL_APPROVED_SCRIPT"], documentary=role == "long")
    dialogue = spoken_tokens(script)
    if not dialogue or report.get("dialogue_id") != studio_ai.identity(dialogue):
        raise ValueError("Missing or stale final soundtrack verification")
    verify_observations(report["scores"], duration)
    return duration


def manifest(journal):
    plan = journal["studio_plan"]
    cycle = journal["cycle"]
    if (plan["cycle_id"] != cycle["cycle_id"] or plan["destinations"] != cycle["destinations"]
            or (plan["brand_version"], plan["render_review_version"], plan["seo_version"]) != (2, 1, 1)
            or plan["policy"] != qualify() or plan["revision"] != os.environ["GITHUB_SHA"]
            or plan["destinations"] != [d for d in daily_cycle.BUNDLES[cycle["current_slot"]]
                                        if d in daily_cycle.enabled_formats()]
            or not plan["destinations"] or plan["errors"]):
        raise ValueError("Unreconciled campaign identity or destinations")
    for dest in plan["destinations"]:
        verify(plan, delivery._role(plan, dest))
    return studio_ai.identity(plan)


def verify_trial(journal):
    plan = journal.get("studio_plan", {})
    if (os.getenv("DRY_RUN") != "true" or plan.get("dry") != "true"
            or journal.get("cycle", {}).get("production_status") != "SANDBOX_VALIDATED"
            or plan.get("destinations") != daily_cycle.enabled_formats()
            or journal.get("pending") or not journal.get("approved_manifest")
            or manifest(journal) != journal["approved_manifest"]):
        raise ValueError("Missing or stale sandbox evidence for enabled formats")
    return journal["approved_manifest"]


def prepare(journal, now, run):
    if now.tzinfo is None:
        raise ValueError("Expected timezone-aware studio clock")
    now = now.astimezone(daily_cycle.IST)
    day = now.date().isoformat()
    cycle = journal.get("cycle", {})
    recovery = os.getenv("STUDIO_RECOVERY") == "true"
    if recovery and journal.get("preflight_day") != day and (not cycle or cycle["publishing_status"] == "COMPLETE"
                     or cycle.get("production_status") in ("NEEDS_OPERATOR", "SANDBOX_VALIDATED")
                     or cycle.get("retry", 0) > now.timestamp()):
        return
    if cycle.get("production_status") == "SANDBOX_VALIDATED":
        if os.getenv("STUDIO_MANUAL_TRIAL") == "true":
            return verify_trial(journal)
        return
    if cycle.get("production_status") == "NEEDS_OPERATOR":
        raise RejectedOutput("Studio stopped after a permanent veto")
    if cycle and cycle["publishing_status"] != "COMPLETE" and not daily_cycle.release_window(journal, now):
        return
    if (not cycle or cycle["publishing_status"] == "COMPLETE") and not daily_cycle.due(journal, now):
        return
    policy = qualify()
    if not cycle or cycle["publishing_status"] == "COMPLETE":
        if journal.get("pending"):
            raise ValueError("Reconcile unfinished publication first")
        try:
            studio_ai.preflight()
        except WaitingForProvider:
            journal["preflight_day"] = day
            save(delivery.JOURNAL, journal)
            raise
        journal.pop("preflight_day", None)
        if daily_cycle.claim(journal, day, run, now=now) == "done":
            return
        cycle = journal["cycle"]
        journal["studio_plan"] = dict(day=day, cycle_id=cycle["cycle_id"], revision=os.environ["GITHUB_SHA"],
            policy=policy, destinations=cycle["destinations"], errors=[], brand_version=2,
            render_review_version=1, seo_version=1, run=run, dry=os.environ["DRY_RUN"])
        journal.pop("approved_manifest", None)
        save(delivery.JOURNAL, journal)
    elif not journal.get("approved_manifest"):
        studio_ai.preflight()
    plan = journal["studio_plan"]
    if (plan["policy"] != policy or plan["revision"] != os.environ["GITHUB_SHA"]
            or plan["dry"] != os.environ["DRY_RUN"] or plan["destinations"] != cycle["destinations"]
            or plan["cycle_id"] != cycle["cycle_id"]):
        raise ValueError("Active studio cycle requires the same policy and revision")
    folder = config.TEMP_DIR / cycle["cycle_id"]
    folder.mkdir(exist_ok=True)
    os.environ.update(STUDIO_STAGE_DIR=str(folder), PRODUCTION_CYCLE_ID=cycle["cycle_id"])
    delivery.BUNDLE.mkdir(exist_ok=True)
    for dest in plan["destinations"]:
        role = delivery._role(plan, dest)
        if role in plan:
            continue
        if journal.get("pending") or journal.get("approved_manifest"):
            raise ValueError("Cannot regenerate a frozen release")
        os.environ["PRODUCTION_FORMAT"] = dest
        strategy.log("generation", cycle=cycle["cycle_id"], role=role)
        if dest in ("instagram", "shorts"):
            plan[role] = make_vertical(plan["day"], role, journal)
        elif dest == "youtube":
            delivery.add_long(plan, "1920x1080")
            plan[role]["thumbnail_sha256"] = studio_ai.file_digest(delivery.BUNDLE / "thumbnail.jpg")
        sheet = delivery.BUNDLE / SHEETS[role]
        plan[role]["production_sha256"] = studio_ai.file_digest(sheet)
        duration = verify(plan, role)
        production = delivery.read(sheet)
        category = production["topic"].get("category") if role == "long" else production.get("category")
        plan[role]["feedback_category"] = category or production.get("theme", "")
        script = " ".join(production["FINAL_APPROVED_SCRIPT"].casefold().split())
        key = studio_ai.identity(script)
        history = journal.setdefault("approved_scripts", [])
        if key in history:
            raise RejectedOutput("Duplicate approved script")
        strategy.check_passages(script, journal.get("content_history", {}).values())
        history.append(key)
        cid = strategy.register(journal, role, production, duration)
        plan[role]["content_id"] = cid
        strategy.log("verified", content_id=cid, role=role)
        if role in ("vertical", "short"):
            topics = journal.setdefault("studio_topics", {}).setdefault(role, [])
            topics.append(production.get("topic") or production["part_title"])
            journal.pop("short_draft", None)
        save(delivery.JOURNAL, journal)
    digest = manifest(journal)
    if journal.setdefault("approved_manifest", digest) != digest:
        raise ValueError("Frozen manifest changed")
    cycle.update(production_status="APPROVED" if plan["dry"] == "false" else "SANDBOX_VALIDATED", retry=0)
    save(delivery.JOURNAL, journal)
    save(folder / "manifest.json", dict(sha256=digest, plan=plan))
    return digest


def publish(journal, expected, *, now=None):
    if os.getenv("DRY_RUN") != "false" or not expected or journal.get("approved_manifest") != expected:
        raise ValueError("No live studio release")
    if manifest(journal) != expected:
        raise ValueError("Release integrity mismatch")
    plan = journal["studio_plan"]
    if plan["dry"] != "false":
        raise ValueError("Sandbox release cannot be promoted")
    now = (now or datetime.now(daily_cycle.IST)).astimezone(daily_cycle.IST)
    if not daily_cycle.release_window(journal, now):
        raise WaitingForProvider("Frozen release waiting for its next matching calendar day")
    receipts = (journal.get("pending") or {}).get("receipts", {})
    remaining = [dest for dest in plan["destinations"] if not receipts.get(dest, {}).get("id")]
    accounts = account_check.check(remaining)
    if any(status != "verified" for status in accounts.values()):
        raise WaitingForProvider("Destination verification failed: " + json.dumps(accounts))
    journal["last_daily_slot"] = now.date().isoformat()
    delivery.deliver(plan, journal, expected, plan["run"], plan["destinations"])


def report(journal):
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if not summary:
        return
    with open(summary, "a") as stream:
        cycle = journal.get("cycle", {})
        print("### Tamil studio", cycle.get("current_slot", "-"), cycle.get("publishing_status", "-"), file=stream)
        print("Confirmed platforms:", cycle.get("completed_platforms", []), file=stream)
        print("Estimated inference API cost: $0 (excludes host and storage)", file=stream)
        dbfile = Path(os.environ["STUDIO_HOME"]) / "usage.db"
        if dbfile.exists():
            with closing(sqlite3.connect(dbfile)) as db:
                for row in db.execute("""SELECT date(at,'unixepoch'), role, model, count(*), sum(fallback)
                     FROM calls WHERE at>=strftime('%s','now','start of month') GROUP BY 1,2,3"""):
                    print("- UTC date, role, model, requests, fallback requests:", *row, file=stream)


if __name__ == "__main__":
    os.umask(0o077)
    journal = delivery.read(delivery.JOURNAL) if delivery.JOURNAL.exists() else {}
    if sys.argv[1] == "feedback":
        # A measurement failure must not consume a release retry.
        collect(journal, datetime.now(daily_cycle.IST))
        sys.exit(0)
    if sys.argv[1] == "verify-trial":
        # Read-only validation must never update retry counters or promote a trial.
        if (os.getenv("DRY_RUN") == "true" and not journal.get("approved_manifest")
                and journal.get("cycle", {}).get("production_status") not in ("NEEDS_OPERATOR", "SANDBOX_VALIDATED")):
            sys.exit(3)  # No completed trial; allow a sandbox-only scheduled run.
        verify_trial(journal)
        sys.exit(0)
    try:
        if sys.argv[1] == "prepare":
            digest = prepare(journal, datetime.now(daily_cycle.IST), os.environ["GITHUB_RUN_ID"])
            if digest:
                with open(os.environ["GITHUB_OUTPUT"], "a") as output:
                    print("manifest=" + digest, file=output)
                    if "instagram" in journal["studio_plan"]["destinations"]:
                        print("reel=true", file=output)
        elif sys.argv[1] == "publish":
            publish(journal, os.environ["STUDIO_MANIFEST"])
        else:
            raise ValueError("Unknown studio action")
    except WaitingForProvider:
        if delivery.JOURNAL.exists():
            journal = delivery.read(delivery.JOURNAL)
            if journal.get("cycle") and journal["cycle"]["publishing_status"] != "COMPLETE":
                journal["cycle"].update(production_status="WAITING_FOR_PROVIDER", retry=time.time()+900)
                save(delivery.JOURNAL, journal)
        raise
    except Exception as exc:
        # Never persist a half-built in-memory plan after a veto.
        if delivery.JOURNAL.exists():
            journal = delivery.read(delivery.JOURNAL)
            cycle = journal.get("cycle", {})
            if cycle and cycle.get("publishing_status") != "COMPLETE":
                count = cycle.get("failed_attempts", 0) + 1
                uncertain = any(not r.get("id") for r in journal.get("pending", {}).get("receipts", {}).values())
                terminal = isinstance(exc, RejectedOutput) or uncertain or count >= 3
                cycle.update(failed_attempts=count, retry=time.time()+900,
                             production_status="NEEDS_OPERATOR" if terminal else "INTERRUPTED")
                save(delivery.JOURNAL, journal)
        raise
    finally:
        report(journal)
