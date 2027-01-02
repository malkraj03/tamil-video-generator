"""Remember cited research for adjacent questions, never as evidence for a new claim."""
import json
from urllib.parse import urlsplit

import config


def remember(production, row):
    report = row.get("quality_report", {})
    if (report.get("factual_verification") != "passed" or report.get("final_approval") != "verified"
            or report.get("decision") != "approved"):
        return
    long = row["role"] == "long"
    packet = production["topic"] if long else production
    notes = packet.get("evidence", [])
    scenes = production["FINAL_APPROVED_SCENE_PLAN"]
    ids = production.get("scene_citations", []) if long else [s.get("evidence_ids", []) for s in scenes]
    if len(ids) != len(scenes):
        return
    cited = []
    for i in dict.fromkeys(i for group in ids for i in group):
        if type(i) is not int or not 0 <= i < len(notes):
            continue
        item = notes[i]
        urls = [u for u in item["sources"] if u in packet["sources"]
                and u.startswith("https://") and urlsplit(u).hostname]
        if urls:
            cited.append(dict(note=item["note"], sources=urls))
    if cited:
        row["research"] = cited


def leads(history, category=None):
    result = []
    for row in reversed(history):
        if not row.get("research") or (category and category != row.get("category")):
            continue
        result.append(dict(topic=row["topic"], reviewed=row["generation_day"],
                           detail=row["research"][0]["note"][:220]))
        if len(result) == 4:
            break
    return result


def documentary_leads(category):
    try:
        data = json.loads((config.STATE_DIR / "delivery.json").read_text())
        return leads(list(data["content_history"].values()), category)
    except (OSError, ValueError, KeyError, AttributeError, TypeError, IndexError):
        return []
