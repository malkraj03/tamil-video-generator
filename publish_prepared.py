"""Publish existing validated artifacts without regenerating their content."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import requests

from daily_cycle import enabled_formats, flag
from quality_control import run_qc


def _save(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _fingerprint(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _publish_once(receipt_path, receipt, key, path, upload, persist=_save):
    fingerprint = _fingerprint(path)
    previous = receipt.get(key)
    if previous:
        if previous["sha256"] != fingerprint:
            raise ValueError("Artifact changed after a publishing attempt")
        if previous.get("id"):
            return previous["id"]
        raise RuntimeError("Previous upload outcome is uncertain; reconcile it before retrying")
    receipt[key] = {"sha256": fingerprint, "status": "uploading"}
    persist(receipt_path, receipt)
    media_id = upload()
    if not media_id:
        receipt[key]["status"] = "needs_reconciliation"
        persist(receipt_path, receipt)
        raise RuntimeError("Upload returned no ID; check the platform before retrying")
    receipt[key].update({"id": media_id, "status": "uploaded"})
    persist(receipt_path, receipt)
    return media_id


def _check_vertical(path, minimum, maximum):
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)],
        capture_output=True, text=True, check=True, timeout=30,
    )
    streams = json.loads(probe.stdout)["streams"]
    video = next(s for s in streams if s["codec_type"] == "video")
    audio = next(s for s in streams if s["codec_type"] == "audio")
    vd, ad = float(video["duration"]), float(audio["duration"])
    if not minimum <= vd <= maximum or abs(vd - ad) > .15:
        raise ValueError("Vertical video duration or audio sync failed validation")
    if (video["width"], video["height"]) != (1080, 1920):
        raise ValueError("Vertical output must be 1080x1920")


def publish_youtube(manifest_path):
    if "youtube" not in enabled_formats() or not flag("ENABLE_AUTONOMOUS_PUBLISHING"):
        raise RuntimeError("PAUSED_BY_FEATURE_FLAG")
    from seo_package import local_package, upload_fields
    from youtube_uploader import YouTubeUploader
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    passed, issues = run_qc(
        Path(manifest["video_path"]), Path(manifest["audio_path"]),
        Path(manifest["thumbnail_path"]), manifest["title"], manifest["description"],
    )
    if not passed:
        raise ValueError("; ".join(issues))
    short = manifest.get("short_path")
    if short:
        _check_vertical(short, 15, 60)
    receipt_path = manifest_path.with_name(manifest_path.stem + "_publication.json")
    receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
    production = manifest.get("production") or {"topic": manifest["title"]}
    if not receipt.get("video"):
        long_copy = upload_fields("long", local_package(manifest["video_path"], "long", production))
    if short and not receipt.get("short"):
        short_copy = upload_fields("short", local_package(short, "short", {"topic": production["topic"]}))
    uploader = YouTubeUploader()
    if not uploader.youtube:
        raise RuntimeError("YouTube authentication failed")
    video_id = _publish_once(
        receipt_path, receipt, "video", manifest["video_path"],
        lambda: uploader.upload_video(
            manifest["video_path"], **long_copy, privacy_status="public",
        ),
    )
    receipt["video"]["url"] = f"https://www.youtube.com/watch?v={video_id}"
    receipt["video"]["thumbnail_set"] = uploader.set_thumbnail(video_id, manifest["thumbnail_path"])
    if short:
        short_id = _publish_once(
            receipt_path, receipt, "short", short,
            lambda: uploader.upload_video(
                short, **short_copy, privacy_status="public",
            ),
        )
        receipt["short"]["url"] = f"https://www.youtube.com/shorts/{short_id}"
    for key in ("video", "short"):
        if receipt.get(key, {}).get("id"):
            status = uploader.get_video_status(receipt[key]["id"])
            receipt[key]["platform_status"] = status.get("status") if status else None
    _save(receipt_path, receipt)
    return receipt


def publish_instagram(manifest_path, video_url=None):
    from seo_package import local_package
    from instagram_story_engine import InstagramStoryEngine
    from instagram_uploader import InstagramUploader, GRAPH_BASE
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("format") == "explainer":
        return publish_instagram_explainer(manifest_path, manifest, video_url)
    episode, path = manifest["episode"], manifest["reel_path"]
    _check_vertical(path, 45, 75)
    engine = InstagramStoryEngine()
    state = engine.load_state()
    if not state or state["series_id"] != episode["series_id"]:
        raise ValueError("Rendered reel no longer matches the active series")
    receipt_path = manifest_path.with_name(manifest_path.stem + "_publication.json")
    receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
    existing = next((p for p in state.get("published", [])
                     if p["part_number"] == episode["part_number"]), None)
    if existing:
        return {"already_published": True, "id": existing.get("media_id")}
    expected = state["parts"][state["next_part_index"]]["part_number"]
    if expected != episode["part_number"]:
        raise ValueError("Reel would publish out of series order")
    if not receipt.get("reel"):
        caption = local_package(path, "vertical", episode)["caption"]
    uploader = InstagramUploader()
    if not uploader.enabled:
        raise RuntimeError("Instagram uploader is not configured")
    media_id = _publish_once(receipt_path, receipt, "reel", path,
                             lambda: uploader.upload_reel(path, caption, video_url=video_url))
    # Receipt is saved first, so a state-write failure cannot cause a duplicate post.
    engine.mark_part_complete(state, episode, path, media_id)
    receipt["reel"]["state_advanced"] = True
    response = requests.get(
        f"{GRAPH_BASE}/{media_id}", params={"fields": "id,permalink"},
        headers={"Authorization": "Bearer " + uploader.access_token}, timeout=30,
    )
    if response.ok:
        receipt["reel"]["url"] = response.json().get("permalink")
        receipt["reel"]["verified"] = response.json().get("id") == media_id
    _save(receipt_path, receipt)
    return receipt


def publish_instagram_explainer(manifest_path, manifest, video_url=None):
    """Publish the independent explainer series without consuming a fiction episode."""
    from instagram_uploader import InstagramUploader, GRAPH_BASE
    path = manifest["reel_path"]
    _check_vertical(path, 60, 120)
    receipt_path = manifest_path.with_name(manifest_path.stem + "_publication.json")
    receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
    if not receipt.get("reel"):
        from seo_package import local_package
        caption = local_package(path, "explainer", {"topic": manifest["caption"]})["caption"]
    uploader = InstagramUploader()
    if not uploader.enabled:
        raise RuntimeError("Instagram uploader is not configured")
    def remember_container(container_id):
        receipt["reel"]["container_id"] = container_id
        _save(receipt_path, receipt)
    media_id = _publish_once(
        receipt_path, receipt, "reel", path,
        lambda: uploader.upload_reel(path, caption, video_url=video_url,
                                    on_container=remember_container),
    )
    receipt["reel"]["format"] = "explainer"
    receipt["reel"]["state_advanced"] = False
    response = requests.get(
        f"{GRAPH_BASE}/{media_id}", params={"fields": "id,permalink"},
        headers={"Authorization": "Bearer " + uploader.access_token}, timeout=30,
    )
    if response.ok:
        receipt["reel"]["url"] = response.json().get("permalink")
        receipt["reel"]["verified"] = response.json().get("id") == media_id
    _save(receipt_path, receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--youtube-manifest", type=Path)
    parser.add_argument("--instagram-manifest", type=Path)
    parser.add_argument("--instagram-video-url", help="Public HTTPS URL of this exact reel, if hosted")
    args = parser.parse_args()
    if not (args.youtube_manifest or args.instagram_manifest):
        parser.error("Provide an explicit prepared manifest to publish")
    if args.youtube_manifest:
        print(json.dumps(publish_youtube(args.youtube_manifest), ensure_ascii=False, indent=2))
    if args.instagram_manifest:
        print(json.dumps(publish_instagram(args.instagram_manifest, args.instagram_video_url),
                         ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
