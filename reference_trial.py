"""Blind diagnostic on eight human Tamil clips from Google FLEURS (CC BY 4.0)."""
import base64
import csv
import hashlib
import json
import os
import tarfile
from pathlib import Path

import studio_media
import tamil_asr_probe
from speech_verification import tokens


REVISION = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"
DATA = {"dev.tsv": "0a5ad9f10d3284f48c268e947efba178ec41c368dce191f652a09a6697a54a8b",
        "audio/dev.tar.gz": "63faa53c804949dae73c9a953927fb50d59540830261cff374588ba4c901f09e"}


def readings(wav):
    cues = json.loads(studio_media.transcribe(Path(os.environ["STUDIO_MODELS"]) / "whisper-ta", {"audio": wav}))
    return cues, tamil_asr_probe.transcribe(Path(os.environ["TAMIL_ASR_DIR"]), wav)


def samples(folder):
    for name, expected in DATA.items():
        with (folder / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("Unexpected FLEURS split")
    selected = {}
    seen = set()
    with (folder / "dev.tsv").open(encoding="utf-8") as stream:
        for row in csv.reader(stream, delimiter="\t"):
            if row[0] not in seen and 32000 <= int(row[5]) <= 160000 and tokens(row[3]):
                selected[row[1]] = row[3]
                seen.add(row[0])
            if len(selected) == 8:
                break
    if len(selected) != 8:
        raise ValueError("Insufficient reference clips")
    with tarfile.open(folder / "audio/dev.tar.gz", "r|gz") as archive:
        for member in archive:
            name = Path(member.name).name
            if name in selected and member.isfile() and 0 < member.size <= 1024**2:
                with archive.extractfile(member) as stream:
                    yield selected.pop(name), base64.b64encode(stream.read()).decode()
                if not selected:
                    return
    raise ValueError("Missing reference clips")


def calibrate(folder):
    report = dict(dataset="google/fleurs:ta_in:dev", revision=REVISION, count=0, whisper=0, ctc=0,
                  both=0, disagreement=0, release_eligible=False)
    for text, wav in samples(folder):
        cues, other = readings(wav)
        expected = tokens(text)
        left, right = tokens(" ".join(c["text"] for c in cues)), tokens(other)
        report["count"] += 1
        report["whisper"] += left == expected
        report["ctc"] += right == expected
        report["both"] += left == right == expected
        report["disagreement"] += left != right
    print("::notice::Human reference exact matches: " + json.dumps(report), flush=True)
    return report


if __name__ == "__main__":
    from huggingface_hub import hf_hub_download

    for name in DATA:
        hf_hub_download("google/fleurs", "data/ta_in/" + name, repo_type="dataset", revision=REVISION,
                        local_dir=os.environ["STUDIO_MODELS"], token=False)
