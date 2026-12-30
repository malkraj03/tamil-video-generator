"""Offline paired reviewer comparison. Never calls a provider or approves a release."""
import argparse
import json
from pathlib import Path

from config import EDITORIAL_MIN_SCORE
from creative_audition import review_cases
from editorial_review import CRITERIA, _scorecard, _VERDICT_SCHEMA, fingerprint, review_prompt
from quota_limits import CREATIVE, STRUCTURED


def prompts():
    return {name: review_prompt(brand, draft, context)
            for name, brand, draft, context in review_cases()}


def template():
    return {"suite": fingerprint([prompts(), _VERDICT_SCHEMA, EDITORIAL_MIN_SCORE]),
            "cases": {name: {CREATIVE: None, STRUCTURED: None, "judge_note": "", "accepted": False}
                      for name in prompts()}}


def qualify(report):
    expected = template()
    if report["suite"] != expected["suite"] or report["cases"].keys() != expected["cases"].keys():
        raise ValueError("Wrong editorial benchmark suite")
    for name, pair in report["cases"].items():
        note = pair["judge_note"]
        if pair["accepted"] is not True or not isinstance(note, str) or not note.strip():
            raise ValueError(f"{name}: missing independent human comparison")
        reference, candidate = (_scorecard(json.dumps(pair[m])) for m in (CREATIVE, STRUCTURED))
        for field in ("unsupported_claims", "fixes"):
            if bool(reference[field]) != bool(candidate[field]):
                raise ValueError(f"{name}: mandatory findings disagree")
        for criterion in CRITERIA:
            a, b = reference["scores"][criterion], candidate["scores"][criterion]
            if (a < EDITORIAL_MIN_SCORE) != (b < EDITORIAL_MIN_SCORE):
                raise ValueError(f"{name}: {criterion} threshold disagreement")
        defect = {"broken_handoff": "scene_continuity", "false_moon": "factual_accuracy"}.get(name)
        if not defect:
            control = "scene_continuity" if name == "pilot" else "factual_accuracy"
            if candidate["scores"][control] < EDITORIAL_MIN_SCORE or candidate["unsupported_claims"]:
                raise ValueError(f"{name}: false positive on control")
        if defect and any(card["scores"][defect] >= EDITORIAL_MIN_SCORE or not card["fixes"]
                          for card in (reference, candidate)):
            raise ValueError(f"{name}: missed mandatory veto")
        if name == "false_moon" and not candidate["unsupported_claims"]:
            raise ValueError("Missing unsupported lunar claim")
    return fingerprint(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "check"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    path = args.folder / "comparison.json"
    if args.action == "prepare":
        args.folder.mkdir(parents=True, exist_ok=False)
        for name, prompt in prompts().items():
            (args.folder / f"{name}.txt").write_text(prompt, encoding="utf-8")
        (args.folder / "schema.json").write_text(json.dumps(_VERDICT_SCHEMA, indent=2))
        path.write_text(json.dumps(template(), indent=2))
    else:
        print("Reviewed benchmark digest:", qualify(json.loads(path.read_text(encoding="utf-8"))))
