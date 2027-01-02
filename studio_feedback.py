"""Optional read-only measurements. No generated, estimated or cross-format metrics."""
import json
import logging
import os
import re
from datetime import datetime, timedelta

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

import config
from daily_state import save
from instagram_uploader import GRAPH_BASE
from seo_package import FORMATS
from seo_performance import audience_preferences, opening_experiments


def remember(journal, plan):
    published = journal.setdefault("studio_publications", {})
    for destination, receipt in journal["last_receipts"].items():
        role = {"instagram": "vertical", "shorts": "short", "youtube": "long"}[destination]
        platform, kind = FORMATS[role]
        kind = plan[role].get("content_type", kind)
        cid = plan[role].get("content_id")
        published_at = journal["cycle"]["last_successful_publication"]["at"]
        history = journal.get("content_history", {}).get(cid)
        if history is not None:
            history.update(published=published_at, media_id=receipt["id"])
            # Keep the exact approved public copy after the delivery folder rotates.
            history["published_copy"] = {k: plan[role][k] for k in
                ("title", "description", "instagram_caption", "tags", "seo_sha256") if k in plan[role]}
        details = {k: history[k] for k in ("hook", "duration", "structure") if history and k in history}
        published.setdefault(platform + ":" + receipt["id"], dict(
            platform=platform, content_type=kind, category=plan[role]["feedback_category"],
            media_id=receipt["id"], published=published_at, role=role, content_id=cid,
            sha256=receipt["sha256"], **details))


def measure(row, start):
    media = row["media_id"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", media):
        raise ValueError("Invalid media id")
    if row["platform"] == "Instagram":
        token = os.getenv("STUDIO_INSTAGRAM_INSIGHTS_TOKEN") or os.environ["INSTAGRAM_ACCESS_TOKEN"]
        response = requests.get(f"{GRAPH_BASE}/{media}/insights",
            params={"metric": "reach,shares,saved,ig_reels_avg_watch_time,views,likes,comments"},
            headers={"Authorization": "Bearer " + token},
            allow_redirects=False, timeout=30)
        response.raise_for_status()
        values = {v["name"]: v["values"][0]["value"] for v in response.json()["data"]}
        return dict(**{k: values[k] for k in ("views", "likes", "comments") if k in values},
                    reach=values["reach"], shares=values["shares"], saves=values["saved"],
                    avg_watch_seconds=values["ig_reels_avg_watch_time"]/1000)
    creds = Credentials(token=None, refresh_token=os.environ["STUDIO_ANALYTICS_REFRESH_TOKEN"],
        client_id=os.environ["YOUTUBE_CLIENT_ID"], client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token")
    creds.refresh(Request())
    response = requests.get("https://youtubeanalytics.googleapis.com/v2/reports",
        headers={"Authorization": "Bearer " + creds.token}, allow_redirects=False, timeout=30,
        params=dict(ids="channel==MINE", startDate=start.isoformat(), endDate=(start+timedelta(days=6)).isoformat(),
                    filters="video==" + media,
                    metrics="views,averageViewPercentage,shares,averageViewDuration,likes,comments,subscribersGained"))
    response.raise_for_status()
    keys = ("views", "avg_percentage_viewed", "shares", "avg_view_duration_seconds",
            "likes", "comments", "subscribers_gained")
    return dict(zip(keys, response.json()["rows"][0], strict=True))


def collect(journal, now):
    if os.getenv("DRY_RUN") != "false":
        return
    path = config.STATE_DIR / "feedback.json"
    rows = json.loads(path.read_text()) if path.exists() else {}
    attempts = 0
    for key, entry in reversed(list(journal.get("studio_publications", {}).items())):
        start = datetime.fromisoformat(entry["published"])
        age = (now-start).days
        # Meta returns a lifetime snapshot; do not compare a late sample with day seven.
        if key in rows or age < 7 or (entry["platform"] == "Instagram" and age != 7):
            continue
        if attempts >= 6:
            break
        attempts += 1
        try:
            metrics = measure(entry, start.date())
        except Exception as exc:
            logging.warning("Optional insights unavailable: %s", type(exc).__name__)
            continue
        rows[key] = dict(entry, window_days=7, metrics=metrics)
        save(path, rows)
    patterns = opening_experiments(rows.values())
    categories = {role: audience_preferences(rows.values(), *FORMATS[role])
                  for role in ("short", "vertical", "long")}
    save(config.STATE_DIR / "audience-patterns.json", dict(
        as_of=now.isoformat(), status="test_next" if patterns or any(categories.values()) else "no_supported_pattern",
        category_experiments=categories,
        guidance="Seven-day medians. Exposure is Instagram reach or YouTube views. Watch is percent "
                 "of runtime. Other metrics per 1000 exposures. Associations only, not predictions.",
        experiments=patterns))
