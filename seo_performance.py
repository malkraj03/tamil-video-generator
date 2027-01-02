"""Read-only analysis of supplied, like-for-like Analytics/Insights snapshots."""
import argparse
import json
import math
import os
import re
import statistics
from collections import defaultdict
from pathlib import Path


METRICS = {
    "YouTube": ("impressions", "ctr_percent", "views", "avg_view_duration_seconds", "avg_percentage_viewed",
                "subscribers_gained", "returning_viewers", "shares", "opening_retention_percent"),
    "Instagram": ("reach", "views", "avg_watch_seconds", "shares", "saves", "comments", "profile_visits",
                  "follows", "non_follower_reach", "opening_retention_percent"),
}


OPENINGS = {
    "why": "Ask why a familiar detail looks wrong and show that detail immediately.",
    "how": "Ask how the visible result is possible before demonstrating the mechanism.",
    "what_if": "Pose a clearly hypothetical change and test its consequence.",
    "question": "Invite a concrete prediction with a short question.",
    "statement": "Show an unexpected action and let the first spoken line describe it.",
}


def opening_type(hook):
    if not isinstance(hook, str) or not hook.strip():
        return None
    first = re.split(r"(?<=[.!?])\s+", hook.strip(), maxsplit=1)[0].casefold()
    if re.search(r"என்ன (?:ஆகும்|ஆகுது|நடக்கும்|ஆகும்னு)|\bwhat if\b", first):
        return "what_if"
    if re.search(r"(?:^|[\s\"“])(?:ஏன்|எதுக்கு|எதற்காக|why)(?=[\s?!.,”]|$)", first):
        return "why"
    if re.search(r"(?:^|[\s\"“])(?:எப்படி|எப்டி|how)(?=[\s?!.,”]|$)", first):
        return "how"
    return "question" if "?" in first else "statement"


def opening_experiments(rows):
    """Compare repeated openings with other openings, not a single viral outlier."""
    groups = defaultdict(dict)
    for row in rows:
        if not isinstance(row, dict) or row.get("window_days") != 7:
            continue
        key = tuple(row.get(k) for k in ("platform", "content_type", "category"))
        media = row.get("media_id")
        kind = opening_type(row.get("hook"))
        metrics = row.get("metrics")
        if (not kind or not all(isinstance(v, str) and v.strip() for v in (*key, media))
                or key[0] not in METRICS or not isinstance(metrics, dict)):
            continue
        ig = key[0] == "Instagram"
        exposure = metrics.get("reach" if ig else "views")
        watch = metrics.get("avg_watch_seconds" if ig else "avg_percentage_viewed")
        duration = row.get("duration")
        if not all(type(v) in (float, int) and math.isfinite(v) and v >= 0
                   for v in (exposure, watch, duration, metrics.get("shares"))):
            continue
        if exposure < 100 or duration <= 0:
            continue
        rates = dict(exposure=exposure, watch=100*watch/duration if ig else watch,
                     shares=1000*metrics["shares"]/exposure)
        for metric in ("likes", "saves" if ig else "subscribers_gained"):
            value = metrics.get(metric)
            if type(value) in (int, float) and math.isfinite(value) and value >= 0:
                rates[metric] = 1000*value/exposure
        groups[key][media] = (str(row.get("published", "")), kind, rates)
    results = []
    for key, entries in groups.items():
        recent = sorted(entries.values(), key=lambda item: item[0])[-30:]
        for kind in OPENINGS:
            selected = [r for _, k, r in recent if k == kind]
            peers = [r for _, k, r in recent if k != kind]
            if min(len(selected), len(peers)) < 3:
                continue
            def medians(group):
                return {k: statistics.median(r[k] for r in group)
                        for k in set.intersection(*(set(r) for r in group))}
            a, b = medians(selected), medians(peers)
            # Distribution alone is not preference. Require a sharing lift without losing retention.
            if (a["exposure"] >= 1.1*b["exposure"] and a["watch"] >= b["watch"] > 0
                    and a["shares"] >= max(1, 1.1*b["shares"])):
                results.append(dict(platform=key[0], content_type=key[1], category=key[2],
                                    opening=kind, sample=len(selected), peers=len(peers),
                                    median=a, other_median=b))
    return results


def audience_preferences(rows, platform, content_type):
    """Suggest category experiments only with repeat engagement and watch-through."""
    by_media = {}
    ig = platform == "Instagram"
    for row in rows:
        if (not isinstance(row, dict) or row.get("window_days") != 7
                or (row.get("platform"), row.get("content_type")) != (platform, content_type)):
            continue
        m, cid, category = row.get("metrics"), row.get("media_id"), row.get("category")
        if not isinstance(m, dict) or not all(isinstance(x, str) and x.strip() for x in (cid, category)):
            continue
        exposure = m.get("reach" if ig else "views")
        watch = m.get("avg_watch_seconds" if ig else "avg_percentage_viewed")
        duration = row.get("duration")
        if not all(type(x) in (int, float) and math.isfinite(x) and x >= 0
                   for x in (exposure, duration, watch, m.get("likes"), m.get("shares"))):
            continue
        if exposure < 100 or not duration:
            continue
        by_media[cid] = (str(row.get("published", "")), category, duration,
                         100*watch/duration if ig else watch, m["likes"]/exposure, m["shares"]/exposure)
    recent = sorted(by_media.values(), reverse=True)[:60]
    leads = {}
    for category in sorted({r[1] for r in recent}):
        own = [r for r in recent if r[1] == category]
        length = statistics.median(r[2] for r in own)
        own = [r for r in own if .75*length <= r[2] <= 1.25*length]
        others = [r for r in recent if r[1] != category and .75*length <= r[2] <= 1.25*length]
        if min(len(own), len(others)) < 4:
            continue
        watch, likes, shares = (statistics.median(r[i] for r in own) for i in (3, 4, 5))
        baseline, like_rate, share_rate = (statistics.median(r[i] for r in others) for i in (3, 4, 5))
        if (watch >= baseline > 0 and likes >= max(.005, 1.15*like_rate)
                and shares >= max(.001, share_rate)):
            leads[category] = dict(sample=len(own), peers=len(others), watch_percent=round(watch, 1),
                                   likes_per_1000=round(1000*likes, 1), shares_per_1000=round(1000*shares, 1))
    return leads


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
        duration = row.get("duration")
        if ("avg_watch_seconds" in clean and type(duration) in (int, float)
                and math.isfinite(duration) and duration > 0):
            clean["watch_time_percent"] = 100 * clean["avg_watch_seconds"] / duration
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
    # More seconds watched on a longer Reel need not mean better retention.
    watch = "watch_time_percent" if current.get("duration") else "avg_watch_seconds"
    if min(ratios.get("avg_percentage_viewed", 1), ratios.get(watch, 1),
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
                       if r.get("window_days") == 7 and
                       (r["platform"], r["content_type"], r["category"]) == (platform, content_type, category)]
            if not history:
                return ""
            data = dict(current=max(history, key=lambda r: r["published"]), history=history)
        else:
            data = json.loads(os.getenv("PERFORMANCE_SNAPSHOT") or "{}")
        row = data["current"]
        if (row["platform"], row["content_type"], row["category"]) != (platform, content_type, category):
            return ""
        notes = analyze(row, data["history"])["recommendations"]
        for candidate in opening_experiments([*data["history"], row]):
            if (candidate["platform"], candidate["content_type"], candidate["category"]) == (
                    platform, content_type, category):
                notes.insert(0, OPENINGS[candidate["opening"]])
                break
        return "\nOptional editing experiments (not facts): " + " ".join(notes[:2]) if notes else ""
    except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError):
        return ""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path, help="JSON object with current and history snapshots")
    args = parser.parse_args()
    data = json.loads(args.snapshots.read_text())
    print(json.dumps(analyze(data["current"], data["history"]), ensure_ascii=False, indent=2))
