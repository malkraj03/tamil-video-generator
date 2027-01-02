"""Two-stage scheduled delivery: freeze validated media, then publish exact bytes."""
import argparse
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import config
import campaign
import free_tier
from release_diagnostics import record
import daily_cycle
import production_budget as budget
from automation_runner import run_instagram_pipeline
from daily_state import save
from discovery import discovery_copy, search_ranked_keywords
from generate_once import run_pipeline
from instagram_story_engine import InstagramStoryEngine
from instagram_uploader import InstagramUploader
from model_routing import RouteWindow
from publish_prepared import _check_vertical, _fingerprint, _publish_once
from youtube_uploader import YouTubeUploader
from thumbnail_engine import attach_cover, video_covers
from render_review import review_export, verdict, validate_subtitles
from resilience import Manager, RejectedOutput, RoutesExhausted
from seo_package import make_package, upload_fields

LOG = logging.getLogger("delivery")
ROOT = config.PROJECT_ROOT
BUNDLE = config.TEMP_DIR / "delivery"
JOURNAL = config.STATE_DIR / "delivery.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def approved_hash(plan, role):
    fingerprint = _fingerprint(BUNDLE / f"{role}.mp4")
    if fingerprint != plan[role]["sha256"]:
        raise ValueError("Release file hash mismatch")
    if role == "short" and "thumbnail_sha256" in plan[role]:
        if _fingerprint(BUNDLE / "short.cover.jpg") != plan[role]["thumbnail_sha256"]:
            raise ValueError("Short cover changed after preparation")
    if "sidecars" in plan[role]:
        expected = plan[role]["sidecars"]
        if expected != release_sidecars(role):
            raise ValueError("Release sidecar changed after preparation")
    if plan.get("render_review_version"):
        review = read(BUNDLE / f"{role}.review.json")
        if review.get("status") != "APPROVED" or review.get("sha256") != fingerprint or review.get("role") != role:
            raise ValueError("Approval does not identify this final export")
        verdict(json.dumps(review))
    if plan.get("seo_version") or plan[role].get("seo_sha256"):
        path = BUNDLE / f"{role}.seo.json"
        if _fingerprint(path) != plan[role].get("seo_sha256"):
            raise ValueError("SEO package changed after preparation")
        package = read(path)
        if (package["video_sha256"] != fingerprint or
                any(plan[role].get(k) != v for k, v in upload_fields(role, package).items())):
            raise ValueError("Publishing copy does not match approved SEO package")
    return fingerprint


def release_sidecars(role):
    return {ext: _fingerprint(BUNDLE / f"{role}.{ext}")
            for ext in ("ta.srt", "en.srt", "review.json")}


def validate(path, vertical, captions=None):
    if vertical:
        _check_vertical(path, 15, 180)
    srt = captions or path.with_suffix(".en.srt")
    if not srt.exists() or " --> " not in srt.read_text(encoding="utf-8"):
        raise ValueError(f"Missing English captions for {path.name}")
    # Decode both streams, not just container metadata. Check the final mix too.
    proc = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-xerror",
                           "-i", str(path), "-map", "0:v:0", "-map", "0:a:0",
                           "-vf", "scale=320:-2,blackdetect=d=1.5:pic_th=0.99,freezedetect=n=-60dB:d=4",
                           "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                          capture_output=True, text=True, timeout=900, check=True)
    if "black_start:" in proc.stderr or "lavfi.freezedetect.freeze_start:" in proc.stderr:
        raise ValueError(f"Extended black or frozen picture: {path.name}")
    levels = json.JSONDecoder().raw_decode(proc.stderr[proc.stderr.rfind("{"):])[0]
    if not (-16 <= float(levels["input_i"]) <= -14 and float(levels["input_tp"]) <= -1):
        raise ValueError(f"Final audio outside release levels: {path.name}")


def pack(path, role, title, description, keywords=(), production=None, journal=None, **extras):
    path = Path(path)
    validate(path, role != "long")
    shutil.copyfile(path, BUNDLE / (role + ".mp4"))
    shutil.copyfile(path.with_suffix(".en.srt"), BUNDLE / (role + ".en.srt"))
    spoken = BUNDLE / (role + ".ta.srt")
    if production is not None:
        shutil.copyfile(path.with_suffix(".ta.srt"), spoken)
        if role == "short":
            label = "ORIGINAL FICTION" if production.get("profile") else "TAMIL FACTS"
            cover = BUNDLE / "short.cover.jpg"
            video_covers(path, production["thumbnail_text"], cover, label)
            extras["thumbnail_sha256"] = _fingerprint(cover)
    if role == "vertical":
        label = "SIDE B   /   TAKE 17" if extras.get("premiere") else (
            f"STORY   /   PART {extras['part_number']}" if extras.get("series_id") else "TAMIL FACTS")
        headline = "இது யார் குரல்?" if extras.get("premiere") else title.split("|")[0].strip()
        if production and production.get("thumbnail_text") and not extras.get("premiere"):
            headline = production["thumbnail_text"]
        cover = BUNDLE / "vertical-cover.jpg"
        candidate = BUNDLE / "vertical-poster.mp4"
        window = RouteWindow("cover", ["designed", "motion_frame"])
        try:
            extras["cover_offset_ms"] = 2000
            if window.routes[0] == "designed":
                video_covers(path, headline, cover, label, 13 if extras.get("premiere") else None)
                offset = attach_cover(path, cover, candidate)
                if extras.get("series_id"):
                    _check_vertical(candidate, config.INSTAGRAM_REEL_MIN_SECS, config.INSTAGRAM_REEL_MAX_SECS)
                validate(candidate, True, captions=BUNDLE / "vertical.en.srt")
                candidate.replace(BUNDLE / "vertical.mp4")
                extras["cover_offset_ms"] = offset
        except Exception as exc:
            LOG.warning("Cover unavailable (%s); keeping validated master and choosing a real frame",
                        type(exc).__name__)
            window.success("motion_frame")
        finally:
            candidate.unlink(missing_ok=True)
    if production is not None:
        if journal is None:
            journal = read(JOURNAL) if JOURNAL.is_file() else {}
        portraits = journal.get("portraits", {}).get(production.get("series_id"), {})
        master = BUNDLE / f"{role}.mp4"
        validate_subtitles(master)
        review_input = [_fingerprint(master), _fingerprint(spoken), _fingerprint(master.with_suffix(".en.srt")),
                        production, portraits]
        report = campaign.stage("av_review", review_input, lambda: review_export(
            master, role, production, spoken, portraits=portraits), model=budget.CREATIVE)
        (BUNDLE / f"{role}.review.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
        history = journal.get("seo_openings", {}).get(role, []) + journal.get("queued_openings", {}).get(role, [])
        package = campaign.stage("seo", [review_input, report, history, extras.get("thumbnail_sha256")], lambda: make_package(
            master, role, production, report, spoken, previous=history), model=budget.STRUCTURED)
        destination = BUNDLE / f"{role}.seo.json"
        destination.write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8")
        copy = upload_fields(role, package)
        extras.update(seo_sha256=_fingerprint(destination), seo_opening=package["opening_line"],
                      sidecars=release_sidecars(role))
    else:
        copy = dict(title=title[:100], **discovery_copy(description, search_ranked_keywords(keywords),
                    fiction=bool(extras.get("series_id") or extras.get("premiere")), shorts=role != "long"))
    return dict(**copy, sha256=_fingerprint(BUNDLE / f"{role}.mp4"), **extras)


def story(draft_file=None, journal=None):
    options = {"studio_journal": journal} if os.getenv("STUDIO_MODE") == "local" else {}
    result = run_instagram_pipeline(skip_upload=True, draft_file=draft_file, **options)
    if not result.get("success"):
        if result.get("rejected"):
            raise RejectedOutput(result["error"])
        if os.getenv("GITHUB_ACTIONS") == "true":
            print(f"::error title=Reel not generated::Failed at {result.get('failure_stage', 'preparation')}")
        raise RuntimeError("Story could not be rendered")
    episode = read(Path(result["manifest_path"]))["episode"]
    (BUNDLE / "story-production.json").write_text(json.dumps(episode, ensure_ascii=False), encoding="utf-8")
    return pack(result["reel_path"], "vertical", episode["part_title"],
                "Original fiction / தொடர் கதை\n" + episode["caption"],
                keywords=episode.get("hashtags", []), journal=journal,
                series_id=episode["series_id"], part_number=episode["part_number"], production=episode)


def facts_short(day, journal=None):
    from fact_short import produce
    path, script = produce(day, journal=journal)
    (BUNDLE / "short-production.json").write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")
    return pack(path, "short", script["part_title"], script["caption"], keywords=script["hashtags"],
                production=script, journal=journal)


def _brand_assets(plan, needed):
    changed = False
    renderers = {"shorts": ("short", facts_short), "instagram": ("vertical", story)}
    for dest in needed:
        if dest not in renderers:
            continue
        role, render = renderers[dest]
        if dest not in needed or role in plan:
            continue
        issue = f"Missing {dest} production"
        if free_tier.enabled():
            os.environ["PRODUCTION_FORMAT"] = dest
        try:
            def produce():
                plan[role] = render(plan["day"]) if dest == "shorts" else render()
                if campaign.active():
                    approved_hash(plan, role)
                return plan[role]

            def masters(_):
                sheet = "story-production.json" if role == "vertical" else "short-production.json"
                return [BUNDLE/sheet, *(BUNDLE/f"{role}.{suffix}" for suffix in
                                        ("mp4", "en.srt", "ta.srt", "review.json", "seo.json"))]

            master_key = [config.PICTURE_VERSION, plan["day"], role, bool(os.getenv("TAMIL_ASR_MODEL_DIR"))]
            plan[role] = campaign.stage("approved_master", master_key, produce, masters)
            if campaign.active():
                approved_hash(plan, role)
        except Exception as exc:
            plan.pop(role, None)
            campaign.fail(dest, exc)
            if isinstance(exc, budget.BudgetHold):
                record("QUOTA_HOLD")
            if os.getenv("DRY_RUN") == "true":
                # Keep failed work out of the approved artifact, retaining redacted diagnostics.
                quarantine = BUNDLE.parent / "withheld" / role
                quarantine.mkdir(parents=True, exist_ok=True)
                sheet = "story-production.json" if role == "vertical" else "short-production.json"
                for path in BUNDLE.iterdir():
                    if (path.name == sheet or path.name.startswith((role+".", role+"-"))) and not path.name.endswith(".rejected.json"):
                        path.replace(quarantine / path.name)
            if free_tier.enabled():
                budget.finish(dest, budget.failure_status(exc))
            # For unclassified failures show the code location, not arbitrary provider text.
            frames = [f for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).parent == ROOT]
            where = f"{Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else "provider"
            reason = str(exc) if isinstance(exc, (RejectedOutput, RoutesExhausted)) else type(exc).__name__
            LOG.warning("%s production unavailable at %s: %s", dest, where, reason)
            if os.getenv("GITHUB_ACTIONS") == "true":
                print(f"::error title={dest} not prepared::Generation or review stopped at {where}: {reason}")
            if issue not in plan["errors"]:
                plan["errors"].append(issue)
            if campaign.active() and free_tier.enabled():
                # A terminal staging failure prevents promotion of the whole
                # revision. Don't spend the other format's quota on a dead run.
                with budget.ledger() as state:
                    failure = campaign.current(state)["failures"].get(dest, {})
                if failure.get("status") in campaign.STOP:
                    LOG.warning("Stopping staging after terminal %s failure; preserving unused quota", dest)
                    break
        else:
            if free_tier.enabled():
                budget.finish(dest, "APPROVED")
            plan["errors"] = [e for e in plan["errors"] if e != issue]
            changed = True
    return changed


def _role(plan, dest):
    if plan.get("brand_version") == 2 and dest == "shorts":
        return "short"
    return "long" if dest == "youtube" else "vertical"


def premiere():
    for script in ("tape_story_preview.py", "story_fact_short.py"):
        subprocess.run([sys.executable, str(ROOT / script)], check=True, cwd=ROOT, timeout=3600)
    path = config.VIDEO_DIR / "side_b_story_pilot_reels_shorts.mp4"
    meta = read(path.with_suffix(".json"))
    if meta["preview_only"]:
        raise ValueError("A sound-only study cannot be published")
    return pack(path, "vertical", **meta["youtube_shorts"], premiere=True,
                keywords=["SideB", "CassetteTape", "MagneticRecording", "TamilScience"])


def add_long(plan, resolution):
    if "youtube" not in daily_cycle.enabled_formats():
        raise budget.BudgetHold("PAUSED_BY_FEATURE_FLAG")
    if free_tier.enabled():
        os.environ["PRODUCTION_FORMAT"] = "youtube"
    release = plan.get("generation_key") or os.getenv("RECOVERED_ARTIFACT") or os.getenv("DELIVERY_ARTIFACT")
    checkpoint = None
    if os.getenv("STUDIO_MODE") == "local":
        checkpoint = Path(os.environ["STUDIO_STAGE_DIR"]) / "documentary.json"
    elif release and os.getenv("DRY_RUN") != "true":
        # Old and new runners share this cache, but unrelated deliveries never share scripts.
        key = hashlib.sha256(release.encode()).hexdigest()
        checkpoint = config.AUDIO_DIR / "speech_cache" / "editorial" / f"{key}.json"
    def render_documentary():
        result = run_pipeline(skip_upload=True, resolution=resolution, editorial_checkpoint=checkpoint,
                              make_excerpt=plan.get("brand_version") != 2)
        if not result.get("success"):
            stage = result.get("failure_stage", "generation")
            if os.getenv("GITHUB_ACTIONS") == "true":
                print(f"::error title=Long-form not generated::Failed at {stage}. See the pipeline error in this step.")
            raise ValueError(f"Long render failed at {stage}")
        return read(Path(result["manifest_path"]))

    def documentary_files(manifest):
        master = Path(manifest["video_path"])
        return [master, master.with_suffix(".ta.srt"), master.with_suffix(".en.srt"), Path(manifest["thumbnail_path"])]

    if os.getenv("STUDIO_MODE") == "local":
        manifest = campaign.stage("documentary_master", [config.PICTURE_VERSION, resolution, plan["cycle_id"]],
                                  render_documentary, documentary_files)
    else:
        manifest = render_documentary()
    if manifest.get("production"):
        (BUNDLE / "documentary-production.json").write_text(json.dumps(manifest["production"], ensure_ascii=False), encoding="utf-8")
    shutil.copyfile(manifest["thumbnail_path"], BUNDLE / "thumbnail.jpg")
    plan["long"] = pack(manifest["video_path"], "long", manifest["title"], manifest["description"],
                        keywords=manifest.get("tags", []), production=manifest.get("production"))
    if free_tier.enabled() and os.getenv("STUDIO_MODE") != "local":
        budget.finish("youtube", "APPROVED")
    return manifest


def prepare(day, journal, resolution):
    Manager().guard()
    if campaign.active():
        with budget.ledger() as state:
            day = campaign.current(state)["release_day"]
    elif os.getenv("STAGING_CAMPAIGN") == "true":
        campaign.promote(journal, day, journal["cycle"]["destinations"], BUNDLE)
        return
    if journal.get("pending"):
        raise RuntimeError("Restore the pending bundle before rendering another")
    BUNDLE.mkdir(exist_ok=True)
    plan = {"day": day, "errors": [], "brand_version": 2, "render_review_version": 1, "seo_version": 1}
    formats = daily_cycle.enabled_formats()
    if free_tier.enabled():
        reserved = os.getenv("RESERVED_FORMATS", "").split(",")
        if not set(reserved).issubset(formats):
            raise budget.BudgetHold("No formats admitted for generation")
        formats = reserved
    if not formats or not daily_cycle.generation_enabled():
        raise budget.BudgetHold("PAUSED_BY_FEATURE_FLAG")
    plan["destinations"] = formats
    if os.getenv("AUTOMATION_STATE_GIT") and os.getenv("DRY_RUN") != "true":
        # Before any provider call, record enough to restart even if no MP4 is produced.
        intent = journal.setdefault("preparing", {"day": day, "generation_key": os.environ["DELIVERY_ARTIFACT"],
                                                  "destinations": formats})
        save(JOURNAL, journal)
        plan.update(intent)
        if journal.get("cycle"):
            cycle = journal["cycle"]
            if set(formats) != set(cycle.get("destinations", daily_cycle.BUNDLES[cycle["current_slot"]])) or cycle["cycle_id"] != os.getenv("PRODUCTION_CYCLE_ID"):
                raise ValueError("Reservation does not identify the current production bundle")
            plan["cycle_id"] = cycle["cycle_id"]
    try:
        if "youtube" in formats:
            add_long(plan, resolution)
    except Exception as exc:
        if free_tier.enabled():
            budget.finish("youtube", budget.failure_status(exc))
        LOG.warning("Long-form unavailable (%s)", type(exc).__name__)
        plan.pop("long", None)
        plan["errors"].append("Long-form generation failed")

    _brand_assets(plan, daily_cycle.production_order(journal, formats) if journal.get("cycle") else formats)
    if not any(plan.get(k) for k in ("long", "short", "vertical")):
        if free_tier.enabled():
            with budget.ledger() as state:
                waits = [state["jobs"].get(f"{budget.worker()}:{dest}", {}).get("status") for dest in formats]
            if waits and all(status in ("WAITING_FOR_QUOTA", "WAITING_FOR_PROVIDER") for status in waits):
                reason = "WAITING_FOR_PROVIDER" if "WAITING_FOR_PROVIDER" in waits else "WAITING_FOR_QUOTA"
                if os.getenv("GITHUB_OUTPUT"):
                    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
                        print(f"waiting=true\nwait_reason={reason}", file=out)
                if os.getenv("GITHUB_STEP_SUMMARY"):
                    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
                        print("No release approved:", ", ".join(f"{d}: {s}" for d, s in zip(formats, waits)), file=out)
                LOG.warning("%s: no release approved; retaining recovery intent", reason)
                return
        raise RuntimeError("; ".join(plan["errors"]))
    (BUNDLE / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    for issue in plan["errors"]:
        LOG.warning("Partial release: %s", issue)


def add_vertical(plan, journal, manifest):
    def facts():
        if not manifest.get("short_path"):
            raise ValueError("No narrated facts Short available")
        return pack(manifest["short_path"], "vertical", manifest["title"], manifest["description"],
                    keywords=manifest.get("tags", []))

    choices = {"story": story}
    if manifest.get("short_path"):
        choices = {"facts": facts, **choices} if journal.get("last_vertical") == "story" else {**choices, "facts": facts}
    if not journal.get("premiere_sent") and os.getenv("DISABLE_3D_PREMIERE") != "true":
        choices = {"premiere": premiere, **choices}
    window = RouteWindow("vertical", choices)
    for name in window.routes:
        try:
            plan["vertical"] = choices[name]()
        except Exception as exc:
            LOG.warning("%s unavailable (%s); trying next narrated format", name, type(exc).__name__)
            continue
        window.success(name)
        return True
    if "No vertical format passed validation" not in plan["errors"]:
        plan["errors"].append("No vertical format passed validation")
    return False


def repair_long(journal, resolution):
    Manager().guard()
    plan = read(BUNDLE / "plan.json")
    pending = journal["pending"]
    if plan["day"] != pending["day"] or pending["artifact"] != os.environ["RECOVERED_ARTIFACT"]:
        raise ValueError("Restored bundle does not match pending release")
    if "long" in plan or "youtube" not in pending["destinations"]:
        return False
    if pending["receipts"].get("youtube"):
        raise ValueError("Do not regenerate a previously attempted upload")
    try:
        add_long(plan, resolution)
    except Exception as exc:
        LOG.warning("Missing long-form still unavailable (%s); retaining original bundle", type(exc).__name__)
        if all(pending["receipts"].get(dest, {}).get("id")
               for dest in pending["destinations"] if dest != "youtube"):
            raise RuntimeError("Long-form repair failed; other destinations already confirmed") from exc
        return False
    plan["errors"] = [e for e in plan["errors"] if e != "Long-form generation failed"]
    (BUNDLE / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    return True


def repair_bundle(journal, resolution):
    # repair_long also verifies the recovered day and artifact before any work.
    repaired = repair_long(journal, resolution)
    plan = read(BUNDLE / "plan.json")
    pending = journal["pending"]
    vertical = {"shorts", "instagram"}.intersection(pending["destinations"])
    if plan.get("brand_version") == 2:
        missing = {dest for dest in vertical if _role(plan, dest) not in plan}
        if any(pending["receipts"].get(dest) for dest in missing):
            raise ValueError("Cannot replace previously attempted platform media")
        if _brand_assets(plan, missing):
            (BUNDLE / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            repaired = True
        return repaired
    if not vertical or "vertical" in plan:
        return repaired
    if any(pending["receipts"].get(dest) for dest in vertical):
        raise ValueError("Cannot replace an attempted vertical upload; reconcile the original artifact")
    if not add_vertical(plan, journal, {}):
        if all(pending["receipts"].get(dest, {}).get("id") for dest in set(pending["destinations"]) - vertical):
            raise RuntimeError("Vertical repair failed; other destinations already confirmed")
        return repaired
    plan["errors"] = [e for e in plan["errors"] if e != "No vertical format passed validation"]
    (BUNDLE / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    return True


def send_reel(path, caption, remember, cover_offset_ms=None):
    client = InstagramUploader()
    if not client.enabled:
        raise ValueError("Instagram credentials missing")
    url = os.getenv("IG_ARTIFACT_VIDEO_URL") or None
    bucket_name = None if free_tier.enabled() else os.getenv("REEL_STAGING_BUCKET")
    window = RouteWindow("staging", ["bucket", "artifact"]) if bucket_name and url else None
    if bucket_name and (not window or window.routes[0] == "bucket"):
        endpoint = os.getenv("REEL_STAGING_ENDPOINT") or None
        try:
            if endpoint and not endpoint.startswith("https://"):
                raise ValueError("Instagram staging endpoint must use HTTPS")
            import boto3
            storage = boto3.client("s3", endpoint_url=endpoint)
            bucket, key = os.environ["REEL_STAGING_BUCKET"], f"reels/{_fingerprint(path)}.mp4"
            storage.upload_file(str(path), bucket, key, ExtraArgs={"ContentType": "video/mp4"})
            url = storage.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key},
                                                 ExpiresIn=3600)
        except Exception as exc:
            # No Meta container exists yet, so switching transport cannot double-post.
            LOG.warning("Private Reel staging failed (%s)", type(exc).__name__)
            if window:
                window.success("artifact")
    if url is None and os.getenv("GITHUB_ACTIONS") == "true":
        LOG.error("Instagram not attempted: no hosted Reel URL; inspect staging steps or bucket configuration")
        raise RuntimeError("Reel HTTPS staging unavailable; retaining artifact, no binary upload attempted")
    # Creating or ingesting a container does not post anything; record the
    # uncertain boundary immediately BEFORE media_publish, not before ingestion.
    options = {"thumb_offset": cover_offset_ms} if cover_offset_ms is not None else {}
    return client.upload_reel(str(path), caption, video_url=url, before_publish=remember, **options)


def deliver(plan, journal, artifact, run_id, destinations, *, freeze_only=False):
    if os.getenv("DRY_RUN") == "true" and (os.getenv("GITHUB_ACTIONS") == "true" or campaign.active()):
        raise budget.BudgetHold("Dry run cannot enter live delivery")
    promotion = os.getenv("STAGING_CAMPAIGN") == "true"
    if promotion:
        campaign.authorize_delivery(journal, plan, destinations, freeze_only)
    if os.getenv("GITHUB_ACTIONS") == "true" and free_tier.enabled():
        if not set(journal.get("pending", {}).get("destinations", destinations)) <= set(daily_cycle.enabled_formats()):
            raise budget.BudgetHold("PAUSED_BY_FEATURE_FLAG")
        if not freeze_only and not daily_cycle.flag("ENABLE_AUTONOMOUS_PUBLISHING"):
            return
    day = plan["day"]
    if journal.get("completed_day") == day:
        return
    pending = journal.setdefault("pending", dict(day=day, artifact=artifact, run_id=run_id,
                                                  destinations=destinations, receipts={}))
    if promotion:
        if pending.setdefault("campaign_id", plan["campaign_id"]) != plan["campaign_id"]:
            raise budget.BudgetHold("Original campaign must be reconciled")
    if journal.get("cycle"):
        if plan.get("cycle_id") != journal["cycle"]["cycle_id"]:
            raise ValueError("Frozen bundle does not identify the current cycle")
        if (plan.get("brand_version"), plan.get("render_review_version"), plan.get("seo_version")) != (2, 1, 1):
            raise ValueError("Cycle delivery requires independent editorial, audiovisual and SEO approval")
        daily_cycle.progress(journal, pending)
    # Check every attempted destination before any new upload, even if the
    # artifact pointer hasn't changed. A plan and MP4 can agree with each
    # other without matching the media identified by the durable receipt.
    checked = {}
    for dest, receipt in pending["receipts"].items():
        role = _role(plan, dest)
        if role not in checked:
            checked[role] = _fingerprint(BUNDLE / f"{role}.mp4")
        if checked[role] != receipt["sha256"] or checked[role] != plan.get(role, {}).get("sha256"):
            raise ValueError("Bundle changed a previously attempted upload")
    if pending["day"] == day and pending["artifact"] != artifact and pending["artifact"] == os.getenv("RECOVERED_ARTIFACT"):
        pending.update(run_id=run_id, artifact=artifact)
    if (pending["day"], pending["artifact"]) != (day, artifact):
        raise ValueError("Pending run does not match this bundle")
    if journal.get("preparing"):
        if journal["preparing"].get("generation_key") != plan.get("generation_key"):
            raise ValueError("Prepared bundle does not match the generation checkpoint")
        del journal["preparing"]
    if journal.get("cycle") and freeze_only:
        stock = journal.setdefault("approved_inventory", {})
        for dest in pending["destinations"]:
            role = _role(plan, dest)
            if role in plan and not pending["receipts"].get(dest, {}).get("id"):
                digest = approved_hash(plan, role)
                stock[f"{plan['cycle_id']}:{dest}"] = dict(destination=dest, sha256=digest,
                    artifact=artifact, run_id=run_id, cycle_id=plan["cycle_id"])
    save(JOURNAL, journal)
    if freeze_only:
        return
    receipts, failures = pending["receipts"], []
    yt = None
    for channel in pending["destinations"]:
        role = _role(plan, channel)
        item = plan.get(role)
        if not item:
            LOG.error("%s not attempted: no validated %s in prepared bundle", channel, role)
            failures.append(channel)
            continue
        path = BUNDLE / f"{role}.mp4"
        try:
            if role not in checked:
                checked[role] = _fingerprint(path)
            if checked[role] != item["sha256"]:
                raise ValueError("Release file hash mismatch")
            if receipts.get(channel, {}).get("id"):
                continue
            Manager().guard("instagram_publishing" if channel == "instagram" else "youtube_publishing")
            approved_hash(plan, role)
            if channel == "instagram":
                if receipts.get(channel):
                    raise RuntimeError("Unconfirmed media_publish; reconcile before retry")

                def remember():
                    receipts[channel] = {"status": "publishing", "sha256": item["sha256"]}
                    save(JOURNAL, journal)

                options = {"cover_offset_ms": item["cover_offset_ms"]} if "cover_offset_ms" in item else {}
                media = send_reel(path, item.get("instagram_caption", item["description"])[:2200], remember, **options)
                if not media:
                    raise RuntimeError("Instagram did not return a media ID")
                receipts[channel] = {"id": media, "sha256": item["sha256"]}
                save(JOURNAL, journal)
            else:
                yt = yt or YouTubeUploader()
                if not yt.youtube:
                    raise ValueError("YouTube authentication unavailable")
                video_id = _publish_once(
                    JOURNAL, receipts, channel, path,
                    lambda: yt.upload_video(str(path), item["title"], item["description"][:5000],
                                            item.get("tags", ["Tamil", "shorts" if role == "vertical" else "documentary"]),
                                            category_id=item.get("category_id", "27"),
                                            privacy_status="public"),
                    persist=lambda *_: save(JOURNAL, journal))
                if channel == "youtube" or (role == "short" and item.get("thumbnail_sha256")):
                    poster = "thumbnail.jpg" if channel == "youtube" else "short.cover.jpg"
                    receipts[channel]["thumbnail_set"] = bool(yt.set_thumbnail(video_id, str(BUNDLE / poster)))
                    if not receipts[channel]["thumbnail_set"]:
                        LOG.warning("Video uploaded but YouTube did not accept the custom thumbnail")
                    save(JOURNAL, journal)
        except Exception as exc:
            LOG.error("%s incomplete: %s", channel, type(exc).__name__)
            failures.append(channel)
    if failures:
        daily_cycle.progress(journal, pending)
        for dest in journal.get("cycle", {}).get("completed_platforms", []):
            journal.get("approved_inventory", {}).pop(f"{plan['cycle_id']}:{dest}", None)
        save(JOURNAL, journal)
        raise RuntimeError(f"Incomplete destinations: {', '.join(failures)}; retaining bundle")
    vertical = plan.get("vertical", {})
    if receipts.get("instagram") and vertical.get("series_id"):
        engine = InstagramStoryEngine()
        state = engine.load_state()
        if not state or state["series_id"] != vertical["series_id"]:
            raise ValueError("Cannot advance a different series")
        part = vertical["part_number"]
        if not any(p["part_number"] == part for p in state["published"]):
            episode = state.get("pending_episode") or {}
            if episode.get("part_number") != part:
                raise ValueError("Cannot advance a different episode")
            engine.mark_part_complete(state, episode, "vertical.mp4", receipts["instagram"]["id"])
    if vertical and any(k in receipts for k in ("shorts", "instagram")):
        journal["last_vertical"] = "story" if vertical.get("series_id") else "facts"
        journal["premiere_sent"] = journal.get("premiere_sent", False) or vertical.get("premiere", False)
    journal.update(completed_day=day, last_receipts=receipts)
    if promotion:
        release = journal["campaign_releases"][plan["campaign_id"]]
        release["receipts"].update(receipts)
        if set(release["receipts"]) == set(release["formats"]):
            campaign.move(release, "PUBLISHED")
    daily_cycle.complete(journal, pending)
    if os.getenv("STUDIO_MODE") == "local":
        from studio_feedback import remember
        remember(journal, plan)
    for dest in receipts:
        journal.get("approved_inventory", {}).pop(f"{plan.get('cycle_id')}:{dest}", None)
    for channel in receipts:
        role = _role(plan, channel)
        if plan[role].get("seo_opening"):
            history = journal.setdefault("seo_openings", {})
            history[role] = [*history.get(role, []), plan[role]["seo_opening"]][-30:]
    del journal["pending"]
    save(JOURNAL, journal)
    if plan["errors"]:
        raise RuntimeError("; ".join(plan["errors"]) + "; healthy destinations delivered")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "repair-long", "repair", "freeze", "publish"])
    parser.add_argument("--resolution", choices=["1920x1080", "1280x720"], default="1920x1080")
    parser.add_argument("--skip-youtube", action="store_true")
    parser.add_argument("--skip-instagram", action="store_true")
    args = parser.parse_args()
    journal = read(JOURNAL) if JOURNAL.exists() else {}
    day = journal.get("cycle", {}).get("scheduled_date") or datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    if journal.get("completed_day") == day and not journal.get("pending"):
        LOG.info("Today's bundle has already been delivered")
        return
    if args.action == "prepare":
        prepare(day, journal, args.resolution)
        return
    if args.action in ("repair-long", "repair"):
        if not set(journal["pending"]["destinations"]) <= set(daily_cycle.enabled_formats()):
            raise budget.BudgetHold("PAUSED_BY_FEATURE_FLAG")
        repaired = (repair_bundle if args.action == "repair" else repair_long)(journal, args.resolution)
        with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
            print("repaired=" + str(repaired).lower(), file=stream)
        return
    channels = ([] if args.skip_youtube else ["youtube", "shorts"]) + ([] if args.skip_instagram else ["instagram"])
    if channels:
        plan = read(BUNDLE / "plan.json")
        channels = [c for c in channels if c in plan.get("destinations", channels)]
        if not set(journal.get("pending", {}).get("destinations", channels)) <= set(daily_cycle.enabled_formats()):
            raise budget.BudgetHold("PAUSED_BY_FEATURE_FLAG")
        if args.action == "publish" and not daily_cycle.flag("ENABLE_AUTONOMOUS_PUBLISHING"):
            return
        deliver(plan, journal, os.environ["DELIVERY_ARTIFACT"],
                os.environ["GITHUB_RUN_ID"], channels, freeze_only=args.action == "freeze")


if __name__ == "__main__":
    main()
