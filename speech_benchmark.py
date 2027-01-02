"""Short, non-release A/B test. No storage credentials, video or public transcripts."""
import argparse
import base64
import hashlib
import io
import json
import os
import tempfile
import time
from pathlib import Path

import numpy as np
import requests

from ada_trial import TamilVoice, verify_take
from reference_trial import aggregate, measurements, parallel_available, readings
from speech_verification import tokens
from studio_media import decode_speech
from tiny_voice import TinyVoice, provision


# Microsoft DNS Challenge, DNSMOS P.835 non-personalized model (CC BY 4.0).
SOURCE = ("https://raw.githubusercontent.com/microsoft/DNS-Challenge/"
          "785ab12275d5cf9341c5e946b0eee9f8825ece3b/DNSMOS/DNSMOS/sig_bak_ovr.onnx")
DIGEST = "269fbebdb513aa23cddfbb593542ecc540284a91849ac50516870e1ac78f6edd"
LINES = ("பதில் இல்லை.", "இந்த முறை மீனா மேலே பார்க்கவில்லை.",
         "மூன்றாவது மணி.", "மீனா, அந்த முடிச்சை அவிழ்க்க வேண்டாம்.")


def verified(data):
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Unexpected DNSMOS model")
    return data


def sound_scores(session, wav):
    # Match the model's 9.01s input window by repeating short clips. Raw
    # predictions are not Tamil pronunciation, emotion or release scores.
    pcm = np.resize(decode_speech(wav), (1, 144160))
    scores = session.run(None, {session.get_inputs()[0].name: pcm})[0][0]
    if scores.shape != (3,) or not np.isfinite(scores).all():
        raise ValueError("Invalid DNSMOS output")
    return dict(zip(("signal", "background", "overall"), [round(float(v), 4) for v in scores]))


def compare(clips, benchmark=True):
    modes = [False, True] if benchmark and parallel_available() else [False]
    elapsed = {mode: 0.0 for mode in modes}
    rows = []
    if benchmark:
        for mode in modes:
            readings(clips[0][1], parallel=mode)
    for index, (text, wav) in enumerate(clips):
        answers = []
        for mode in modes if index % 2 == 0 else reversed(modes):
            start = time.perf_counter()
            answers.append(readings(wav, parallel=mode))
            elapsed[mode] += time.perf_counter() - start
        if answers[0] != answers[-1]:
            raise ValueError("Scheduling changed transcripts or timestamps; no recommendation")
        cues, other = answers[0]
        rows.append(measurements(tokens(text), tokens(" ".join(c["text"] for c in cues)), tokens(other)))
    held = [i for i, row in enumerate(rows, 1) if row["whisper"]["wer"][0] or row["ctc"]["wer"][0]]
    critical = [i for i, row in enumerate(rows, 1)
                if any(row[engine][flag] for engine in ("whisper", "ctc")
                       for flag in ("numbers", "possible_negation"))]
    # Attribute mismatches without putting private audio or transcripts in CI logs.
    mismatch_lines = {engine: [i for i, row in enumerate(rows, 1) if row[engine]["wer"][0]]
                      for engine in ("whisper", "ctc")}
    return dict(release_eligible=False, held_lines=held, critical_lines=critical, mismatch_lines=mismatch_lines,
                metrics=aggregate(rows), sequential_ms=round(elapsed[False]*1000),
                parallel_ms=round(elapsed[True]*1000) if True in elapsed else None)


def audition(label, synthesize, session, retake=None):
    clips = []
    start = time.perf_counter()
    for text in LINES:
        with io.BytesIO() as stream:
            synthesize(text).export(stream, format="wav")
            clips.append((text, base64.b64encode(stream.getvalue()).decode()))
    synthesis_ms = round((time.perf_counter() - start)*1000)
    sound = [sound_scores(session, wav) for _, wav in clips]
    report = compare(clips, benchmark=label == "ada")
    report.update(voice=label, synthesis_ms=synthesis_ms, raw_dnsmos=sound)
    if retake and report["held_lines"]:
        # Keep the original A/B metrics intact. A pickup must independently
        # satisfy every take check, not merely improve its edit distance.
        accepted = []
        for number in report["held_lines"]:
            line = clips[number - 1][0]
            check = verify_take(line, retake(line))
            if not check["issues"] and not any(check["metrics"][engine]["wer"][0] for engine in ("whisper", "ctc")):
                accepted.append(number)
        report["accepted_pickups"] = accepted
        report["remaining_holds"] = sorted(set(report["held_lines"]) - set(accepted))
    print("::notice::Voice diagnostic: " + json.dumps(report), flush=True)
    return report


def run(root):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    session = ort.InferenceSession(verified((root / "dnsmos.onnx").read_bytes()),
                                   sess_options=options, providers=["CPUExecutionProvider"])
    reports = []
    with tempfile.TemporaryDirectory() as work:
        for label in ("ada", "female", "male"):
            try:
                if label == "ada":
                    voice = TamilVoice(root / "ada", Path(work))
                    reports.append(audition(label, lambda text: voice.synthesize(text, 1.0), session,
                                            lambda text: voice.synthesize(text, 1.08)))
                else:
                    voice = TinyVoice(root / "tiny")
                    reports.append(audition(label, lambda text: voice.synthesize(text, label), session,
                                            lambda text: voice.synthesize(text, label, pickup=True)))
            except Exception as exc:
                print(f"::error::{label} diagnostic held: {type(exc).__name__}", flush=True)
            finally:
                voice = None
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
            print("```json\n" + json.dumps(reports, indent=2) + "\n```", file=summary)
    if len(reports) != 3:
        raise SystemExit("Incomplete speech comparison; no release")
    if os.getenv("HOSTED_PILOT") == "true" and reports[0]["held_lines"]:
        print(f"::error title=ADA baseline held::Transcript mismatch on lines {reports[0]['held_lines']}; "
              f"critical lines {reports[0]['critical_lines']}. Pickups do not replace the baseline.")
    if all(report["held_lines"] for report in reports):
        raise SystemExit("All narrators have unresolved transcript differences; no release")
    if os.getenv("HOSTED_PILOT") == "true":
        if reports[0]["voice"] != "ada" or reports[0]["held_lines"]:
            raise SystemExit("The pilot's fixed ADA voice did not pass; no narrator substitution")
        with open(os.environ["GITHUB_OUTPUT"], "a") as outputs:
            print("ada=passed", file=outputs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["provision", "compare"])
    args = parser.parse_args()
    root = Path(os.environ["STUDIO_MODELS"])
    if args.action == "provision":
        response = requests.get(SOURCE, timeout=30)
        response.raise_for_status()
        (root / "dnsmos.onnx").write_bytes(verified(response.content))
        provision(root / "tiny")
    else:
        run(root)
