"""Two-stage scheduled delivery: freeze validated media, then publish exact bytes."""
import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import config
from automation_runner import run_instagram_pipeline
from daily_state import save
from generate_once import run_pipeline
from instagram_story_engine import InstagramStoryEngine
from instagram_uploader import InstagramUploader
from publish_prepared import _check_vertical, _fingerprint, _publish_once
from youtube_uploader import YouTubeUploader

LOG = logging.getLogger("delivery")
ROOT = config.PROJECT_ROOT
BUNDLE = config.TEMP_DIR / "delivery"
JOURNAL = config.STATE_DIR / "delivery.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate(path, vertical):
    if vertical:
        _check_vertical(path, 15, 180)
    srt = path.with_suffix(".en.srt")
    if not srt.exists() or " --> " not in srt.read_text(encoding="utf-8"):
        raise ValueError(f"Missing English captions for {path.name}")
    # Decode both streams, not just container metadata. Check the final mix too.
    proc = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-xerror",
                           "-i", str(path), "-map", "0:v:0", "-map", "0:a:0",
                           "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                          capture_output=True, text=True, timeout=900, check=True)
    levels = json.JSONDecoder().raw_decode(proc.stderr[proc.stderr.rfind("{"):])[0]
    if not (-22 <= float(levels["input_i"]) <= -12 and float(levels["input_tp"]) <= -1):
        raise ValueError(f"Final audio outside release levels: {path.name}")


def pack(path, role, title, description, **extras):
    path = Path(path)
    validate(path, role == "vertical")
    shutil.copyfile(path, BUNDLE / (role + ".mp4"))
    shutil.copyfile(path.with_suffix(".en.srt"), BUNDLE / (role + ".en.srt"))
    return dict(title=title[:100], description=description, sha256=_fingerprint(path), **extras)


def story():
    result = run_instagram_pipeline(skip_upload=True)
    if not result.get("success"):
        raise RuntimeError("Story could not be rendered")
    episode = read(Path(result["manifest_path"]))["episode"]
    return pack(result["reel_path"], "vertical", episode["part_title"],
                "Original fiction / தொடர் கதை\n" + episode["caption"],
                series_id=episode["series_id"], part_number=episode["part_number"])


def premiere():
    for script in ("tape_story_preview.py", "story_fact_short.py"):
        subprocess.run([sys.executable, str(ROOT / script)], check=True, cwd=ROOT, timeout=3600)
    path = config.VIDEO_DIR / "side_b_story_pilot_reels_shorts.mp4"
    meta = read(path.with_suffix(".json"))
    if meta["preview_only"]:
        raise ValueError("A sound-only study cannot be published")
    return pack(path, "vertical", **meta["youtube_shorts"], premiere=True)


def prepare(day, journal, resolution):
    if journal.get("pending"):
        raise RuntimeError("Restore the pending bundle before rendering another")
    BUNDLE.mkdir(exist_ok=True)
    plan = {"day": day, "errors": []}
    manifest = {}
    try:
        yt = run_pipeline(skip_upload=True, resolution=resolution)
        if not yt.get("success"):
            raise ValueError("Long render failed")
        manifest = read(Path(yt["manifest_path"]))
        plan["long"] = pack(manifest["video_path"], "long", manifest["title"], manifest["description"])
        shutil.copyfile(manifest["thumbnail_path"], BUNDLE / "thumbnail.jpg")
    except Exception as exc:
        LOG.warning("Long-form unavailable (%s)", type(exc).__name__)
        plan.pop("long", None)
        plan["errors"].append("Long-form generation failed")

    def facts():
        if not manifest.get("short_path"):
            raise ValueError("No narrated facts Short available")
        return pack(manifest["short_path"], "vertical", manifest["title"], manifest["description"])

    choices = [story, facts] if journal.get("last_vertical") != "story" else [facts, story]
    if not journal.get("premiere_sent") and os.getenv("DISABLE_3D_PREMIERE") != "true":
        choices.insert(0, premiere)
    for render in choices:
        try:
            plan["vertical"] = render()
            break
        except Exception as exc:
            LOG.warning("%s unavailable (%s); trying next narrated format", render.__name__, type(exc).__name__)
    if "vertical" not in plan:
        plan["errors"].append("No vertical format passed validation")
    if not (plan.get("long") or plan.get("vertical")):
        raise RuntimeError("; ".join(plan["errors"]))
    (BUNDLE / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    for issue in plan["errors"]:
        LOG.warning("Partial release: %s", issue)


def send_reel(path, caption, remember):
    client = InstagramUploader()
    if not client.enabled:
        raise ValueError("Instagram credentials missing")
    url = None
    if os.getenv("REEL_STAGING_BUCKET"):
        endpoint = os.getenv("REEL_STAGING_ENDPOINT") or None
        if endpoint and not endpoint.startswith("https://"):
            raise ValueError("Instagram staging endpoint must use HTTPS")
        try:
            import boto3
            storage = boto3.client("s3", endpoint_url=endpoint)
            bucket, key = os.environ["REEL_STAGING_BUCKET"], f"reels/{_fingerprint(path)}.mp4"
            storage.upload_file(str(path), bucket, key, ExtraArgs={"ContentType": "video/mp4"})
            url = storage.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key},
                                                 ExpiresIn=3600)
        except Exception as exc:
            # No Meta container exists yet, so switching transport cannot double-post.
            LOG.warning("Private staging failed (%s); trying direct ingestion", type(exc).__name__)
    # Creating or ingesting a container does not post anything; record the
    # uncertain boundary immediately BEFORE media_publish, not before ingestion.
    return client.upload_reel(str(path), caption, video_url=url, before_publish=remember)


def deliver(plan, journal, artifact, run_id, destinations):
    day = plan["day"]
    if journal.get("completed_day") == day:
        return
    pending = journal.setdefault("pending", dict(day=day, artifact=artifact, run_id=run_id,
                                                  destinations=destinations, receipts={}))
    if (pending["day"], pending["artifact"]) != (day, artifact):
        raise ValueError("Pending run does not match this bundle")
    save(JOURNAL, journal)
    receipts, failures = pending["receipts"], []
    yt = None
    for channel in pending["destinations"]:
        role = "long" if channel == "youtube" else "vertical"
        item = plan.get(role)
        if not item:
            continue
        path = BUNDLE / f"{role}.mp4"
        try:
            if _fingerprint(path) != item["sha256"]:
                raise ValueError("Release file hash mismatch")
            if receipts.get(channel, {}).get("id"):
                continue
            if channel == "instagram":
                if receipts.get(channel):
                    raise RuntimeError("Unconfirmed media_publish; reconcile before retry")

                def remember():
                    receipts[channel] = {"status": "publishing", "sha256": item["sha256"]}
                    save(JOURNAL, journal)

                media = send_reel(path, item["description"][:2200], remember)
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
                                            ["Tamil", "shorts" if role == "vertical" else "documentary"],
                                            privacy_status="public"),
                    persist=lambda *_: save(JOURNAL, journal))
                if channel == "youtube":
                    yt.set_thumbnail(video_id, str(BUNDLE / "thumbnail.jpg"))
        except Exception as exc:
            LOG.error("%s incomplete: %s", channel, type(exc).__name__)
            failures.append(channel)
    if failures:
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
    del journal["pending"]
    save(JOURNAL, journal)
    if plan["errors"]:
        raise RuntimeError("; ".join(plan["errors"]) + "; healthy destinations delivered")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "publish"])
    parser.add_argument("--resolution", choices=["1920x1080", "1280x720"], default="1920x1080")
    parser.add_argument("--skip-youtube", action="store_true")
    parser.add_argument("--skip-instagram", action="store_true")
    args = parser.parse_args()
    journal = read(JOURNAL) if JOURNAL.exists() else {}
    day = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    if journal.get("completed_day") == day and not journal.get("pending"):
        LOG.info("Today's bundle has already been delivered")
        return
    if args.action == "prepare":
        prepare(day, journal, args.resolution)
        return
    channels = ([] if args.skip_youtube else ["youtube", "shorts"]) + ([] if args.skip_instagram else ["instagram"])
    if channels:
        deliver(read(BUNDLE / "plan.json"), journal, os.environ["DELIVERY_ARTIFACT"],
                os.environ["GITHUB_RUN_ID"], channels)


if __name__ == "__main__":
    main()
