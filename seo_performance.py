"""Read-only analysis of supplied, like-for-like Analytics/Insights snapshots."""
import argparse
import json
import math
import os
import statistics
from pathlib import Path


METRICS = {
    "YouTube": ("impressions", "ctr_percent", "views", "avg_view_duration_seconds", "avg_percentage_viewed",
                "subscribers_gained", "returning_viewers", "shares", "opening_retention_percent"),
    "Instagram": ("reach", "views", "avg_watch_seconds", "shares", "saves", "comments", "profile_visits",
                  "follows", "non_follower_reach", "opening_retention_percent"),
}


def analyze(current, history):
    keys = ("platform", "content_type", "category", "window_days")
    if not all(current.get(k) for k in (*keys, "media_id")) or current["platform"] not in METRICS:
        raise ValueError("Missing measured platform, media, format, category or observation window")
    if type(current["window_days"]) is not int or current["window_days"] <= 0:
        raise ValueError("Expected a completed observation window in days")
    peers = {p["media_id"]: p for p in history if p.get("media_id") != current["media_id"]
             and p.get("media_id") and all(p.get(k) == current[k] for k in keys)}
    out = dict(media_id=current["media_id"], comparison_count=len(peers), comparisons={}, recommendations=[])
    if current["window_days"] < 7 or len(peers) < 3:
        return {**out, "status": "insufficient_comparable_history"}

    def metrics(row):
        values = row["metrics"]
        clean = {}
        for k in METRICS[current["platform"]]:
            v = values.get(k)
            if v is not None:
                if type(v) not in (float, int) or not math.isfinite(v) or v < 0:
                    raise ValueError("Invalid measured metric: " + k)
                clean[k] = v
        for k, total in (("shares", "views" if current["platform"] == "YouTube" else "reach"),
                         ("saves", "reach"), ("follows", "reach"),
                         ("subscribers_gained", "views")):
            if k in clean and clean.get(total):
                clean[f"{k}_per_1000"] = 1000 * clean[k] / clean[total]
        return clean
    group = [metrics(p) for p in peers.values()]
    for k, v in metrics(current).items():
        values = [r[k] for r in group if k in r]
        if len(values) >= 3:
            median = statistics.median(values)
            out["comparisons"][k] = dict(measured=v, peer_median=median, n=len(values),
                                         ratio=v / median if median else None)
    ratios = {k: v["ratio"] for k, v in out["comparisons"].items() if v["ratio"] is not None}
    rec = out["recommendations"]
    if min(ratios.get("avg_percentage_viewed", 1), ratios.get("avg_watch_seconds", 1),
           ratios.get("opening_retention_percent", 1)) < .8:
        rec.append("Test a shorter setup: show the puzzle on frame one and pay off the first clue sooner.")
    if ratios.get("shares_per_1000", 1) < .8:
        rec.append("Give viewers one concrete comparison or visual callback worth retelling at the end.")
    if ratios.get("impressions", 1) < .75 and ratios.get("ctr_percent", 0) >= .9:
        rec.append("Inspect search terms and traffic-source mix before blaming the title.")
    if ratios.get("impressions", 0) >= 1 and ratios.get("ctr_percent", 1) < .8:
        rec.append("Compare title and thumbnail clarity within the same traffic source.")
    if ratios.get("ctr_percent", 0) >= .9 and ratios.get("avg_percentage_viewed", 1) < .8:
        rec.append("Inspect the opening retention curve for a mismatch with the packaging promise.")
    if ratios.get("avg_view_duration_seconds", 0) >= 1 and ratios.get("subscribers_gained_per_1000", 1) < .8:
        rec.append("Test a clearer channel identity at the ending of a future comparable video.")
    if min(ratios.get("saves_per_1000", 0), ratios.get("shares_per_1000", 0)) >= 1.2:
        rec.append("Review what viewers saved and shared before developing a related episode.")
    return {**out, "status": "directional_comparison" if out["comparisons"] else "no_comparable_metrics",
            "warnings": ["Comparisons are not causal; no published metadata has been changed."]}


def creative_hint(platform, content_type, category):
    """Pass only fixed editorial advice, never user-supplied text or metric values."""
    try:
        if os.getenv("STUDIO_MODE") == "local":
            from config import STATE_DIR
            path = STATE_DIR / "feedback.json"
            if not path.exists():
                return ""
            history = [r for r in json.loads(path.read_text()).values()
                       if (r["platform"], r["content_type"], r["category"]) == (platform, content_type, category)]
            if not history:
                return ""
            data = dict(current=max(history, key=lambda r: r["published"]), history=history)
        else:
            data = json.loads(os.getenv("PERFORMANCE_SNAPSHOT") or "{}")
        row = data["current"]
        if (row["platform"], row["content_type"], row["category"]) != (platform, content_type, category):
            return ""
        notes = analyze(row, data["history"])["recommendations"]
        return "\nOptional editing experiments (not facts): " + " ".join(notes[:2]) if notes else ""
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
        return ""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path, help="JSON object with current and history snapshots")
    args = parser.parse_args()
    data = json.loads(args.snapshots.read_text())
    print(json.dumps(analyze(data["current"], data["history"]), ensure_ascii=False, indent=2))
