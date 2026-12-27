"""Pin an operator-reviewed shot draft to one staging revision, never to publication."""
import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import first_season


def inspect_draft(raw, revision):
    if not re.fullmatch("[0-9a-f]{40}", revision) or len(raw.encode()) > 32000:
        raise ValueError("Invalid staging revision or oversized pilot draft")
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("Invalid pilot draft JSON") from None
    source = first_season.pilot()["scenes"]
    if (not isinstance(data, dict) or set(data) != {"model", "digest", "release_eligible", "scenes"}
            or data["release_eligible"] is not False or not isinstance(data["model"], str)
            or not re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,100}", data["model"])
            or not isinstance(data["digest"], str) or not re.fullmatch("[a-f0-9]{64}", data["digest"])
            or not isinstance(data["scenes"], list) or len(data["scenes"]) != len(source)):
        raise ValueError("Unexpected pilot draft schema or provenance")
    directions = []
    for scene, original in zip(data["scenes"], source, strict=True):
        if (not isinstance(scene, dict) or set(scene) != {"scene_number", "narration", "proposed_direction"}
                or type(scene["scene_number"]) is not int or scene["scene_number"] != original["scene_number"]
                or scene["narration"] != original["narration"]):
            raise ValueError("Pilot draft changes scene order or narration")
        direction = scene["proposed_direction"]
        if (not isinstance(direction, str) or not direction.strip() or len(direction) > 640
                or not direction.isprintable() or direction.strip() in directions):
            raise ValueError("Invalid or repeated pilot direction")
        directions.append(direction.strip())
    pin = hashlib.sha256((revision + "\n" + raw.strip()).encode()).hexdigest()
    return pin, directions


def reviewed_directions():
    raw = os.getenv("STAGING_PILOT_DRAFT", "")
    expected = os.getenv("REVIEWED_PILOT_SHA256", "")
    if not raw and not expected:
        return None
    if os.getenv("DRY_RUN") != "true" or os.getenv("STAGING_CAMPAIGN") != "true":
        raise ValueError("Pilot drafts are staging-only")
    pin, directions = inspect_draft(raw, os.getenv("GITHUB_SHA", ""))
    if pin != expected:
        raise ValueError("Review the exact pilot draft on this revision before staging")
    return directions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("draft", type=Path)
    args = parser.parse_args()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True,
                                       cwd=Path(__file__).parent).strip()
    pin, directions = inspect_draft(args.draft.read_text(encoding="utf-8"), revision)
    for scene, direction in zip(first_season.pilot()["scenes"], directions, strict=True):
        print(f'{scene["scene_number"]}. {scene["narration"]}\n   {direction}')
    print(f"Revision: {revision}\nReview fingerprint (not release approval): {pin}")
