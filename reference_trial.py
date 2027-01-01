"""Blind Tamil ASR diagnostics on Google FLEURS (CC BY 4.0) and rehearsal takes."""
import base64
import csv
import hashlib
import json
import os
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import regex

import studio_media
import tamil_asr_probe
from speech_verification import tokens


REVISION = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"
DATA = {"dev.tsv": "0a5ad9f10d3284f48c268e947efba178ec41c368dce191f652a09a6697a54a8b",
        "audio/dev.tar.gz": "63faa53c804949dae73c9a953927fb50d59540830261cff374588ba4c901f09e"}


def distance(left, right):
    """Unit-cost Levenshtein distance, retaining only the previous row."""
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        row = [i]
        for j, b in enumerate(right, 1):
            row.append(min(row[-1] + 1, previous[j] + 1, previous[j-1] + (a != b)))
        previous = row
    return previous[-1]


def errors(expected, heard):
    if not expected:
        raise ValueError("Missing speech reference")
    # Exclude whitespace from character metrics to isolate segmentation errors.
    left, right = "".join(expected), "".join(heard)
    result = dict(boundaries_only=left == right and expected != heard,
                  numbers=[t for t in expected if any(c.isdecimal() for c in t)] !=
                          [t for t in heard if any(c.isdecimal() for c in t)],
                  possible_negation=[t for t in expected if t.endswith(("இல்லை", "வில்லை", "வேண்டாம்"))] !=
                                    [t for t in heard if t.endswith(("இல்லை", "வில்லை", "வேண்டாம்"))])
    for key, a, b in (("wer", expected, heard), ("cer", left, right),
                      ("ger", regex.findall(r"\X", left), regex.findall(r"\X", right))):
        result[key] = [distance(a, b), len(a)]
    return result


def measurements(expected, whisper, ctc):
    return dict(whisper=errors(expected, whisper), ctc=errors(expected, ctc),
                disagreement=whisper != ctc)


def aggregate(rows):
    if not rows:
        raise ValueError("No recordings to evaluate")
    result = dict(count=len(rows), disagreement=sum(row["disagreement"] for row in rows),
                  both_exact=sum(row["whisper"]["wer"][0] == row["ctc"]["wer"][0] == 0 for row in rows))
    for engine in ("whisper", "ctc"):
        checks = [row[engine] for row in rows]
        metrics = {k: sum(check[k] for check in checks) for k in ("boundaries_only", "numbers", "possible_negation")}
        metrics["exact"] = sum(check["wer"][0] == 0 for check in checks)
        for key in ("wer", "cer", "ger"):
            edits, units = zip(*(check[key] for check in checks))
            metrics[key] = round(sum(edits) / sum(units), 4)
        result[engine] = metrics
    return result


def parallel_available():
    return (hasattr(os, "sched_getaffinity") and len(os.sched_getaffinity(0)) >= 4
            and os.getenv("OMP_NUM_THREADS") == "2")


def readings(wav, parallel=None):
    samples = studio_media.decode_speech(wav, timeout=30)
    if samples.size > 16000 * 30:
        raise ValueError("Reference audio exceeds 30 seconds")
    whisper = Path(os.environ["STUDIO_MODELS"]) / "whisper-ta"
    ctc = Path(os.environ["TAMIL_ASR_DIR"])
    # Keep two cores for CTC. Smaller runners use the same readers sequentially.
    if parallel is None:
        parallel = parallel_available()
    if parallel:
        if not parallel_available():
            raise ValueError("Parallel recognition requires four available CPUs")
        with ThreadPoolExecutor(max_workers=1) as pool:
            other = pool.submit(tamil_asr_probe.transcribe_samples, ctc, samples)
            return studio_media.whisper_cues(whisper, samples, cpu_threads=2), other.result()
    return studio_media.whisper_cues(whisper, samples, cpu_threads=2), tamil_asr_probe.transcribe_samples(ctc, samples)


def samples(folder):
    for name, expected in DATA.items():
        with (folder / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("Unexpected FLEURS split")
    selected = {}
    seen = set()
    remaining = {"MALE": 8, "FEMALE": 8}
    with (folder / "dev.tsv").open(encoding="utf-8") as stream:
        for row in csv.reader(stream, delimiter="\t"):
            if (remaining.get(row[6]) and row[0] not in seen and 32000 <= int(row[5]) <= 160000
                    and tokens(row[3])):
                selected[row[1]] = row[3]
                seen.add(row[0])
                remaining[row[6]] -= 1
            if not any(remaining.values()):
                break
    if len(selected) != 16:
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
    rows = []
    for text, wav in samples(folder):
        cues, other = readings(wav)
        expected = tokens(text)
        left, right = tokens(" ".join(c["text"] for c in cues)), tokens(other)
        rows.append(measurements(expected, left, right))
        report["count"] += 1
        report["whisper"] += left == expected
        report["ctc"] += right == expected
        report["both"] += left == right == expected
        report["disagreement"] += left != right
    report["metrics"] = aggregate(rows)
    print("::notice::Human reference diagnostics: " + json.dumps(report), flush=True)
    return report


if __name__ == "__main__":
    from huggingface_hub import hf_hub_download

    for name in DATA:
        hf_hub_download("google/fleurs", "data/ta_in/" + name, repo_type="dataset", revision=REVISION,
                        local_dir=os.environ["STUDIO_MODELS"], token=False)
