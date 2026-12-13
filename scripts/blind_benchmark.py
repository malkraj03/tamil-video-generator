"""Prepare an offline, blinded comparison. Does not send requests or change routing."""
import argparse
import hashlib
import json
import secrets
from pathlib import Path

CRITERIA = ("spoken_tamil_english", "storytelling_depth", "factual_accuracy",
            "scene_direction", "completeness", "retention_potential")


def prepare(reference, candidate, brief, destination):
    if reference.read_bytes() == candidate.read_bytes():
        raise ValueError("Samples must be distinct")
    samples = [("reference", reference), ("candidate", candidate)]
    secrets.SystemRandom().shuffle(samples)
    destination.mkdir(exist_ok=False)
    key = {}
    for label, (source, path) in zip(("A", "B"), samples):
        sample = path.read_bytes()
        (destination / f"{label}.txt").write_bytes(sample)
        key[label] = {"source": source, "sha256": hashlib.sha256(sample).hexdigest()}
    (destination / "judge.json").write_text(json.dumps({
        "brief_and_evidence": brief.read_text(), "scores": {
            label: dict.fromkeys(CRITERIA) for label in key}, "vetoes": {"A": [], "B": []}}, indent=2))
    (destination / "private-key.json").write_text(json.dumps(key))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("reference", "candidate", "brief", "destination"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    prepare(args.reference, args.candidate, args.brief, args.destination)
