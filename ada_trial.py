"""Offline test voice only: ADA-TTS Tamil by abishek-aiml, CC BY 4.0."""
import base64
import hashlib
import io
import json
import os
import time
import unicodedata
import zipfile
from pathlib import Path

import numpy as np
from pydub import AudioSegment

from reference_trial import aggregate, measurements, readings
from speech_rehearsal import assess, edit_positions
from speech_verification import tokens


REPO = "abishek-aiml/ada-tts-tamil-english-28m"
REVISION = "25291100902e49162a3db5fbb7c8b39812aa0e24"
FILES = {
    "model.onnx": "7621a2b2eb6be819daf28704fbf6e3bc11de65fb9a13e730fe04d3c7df33b442",
    "tokens.json": "268415bd36c7c16e43157c8510bd379c41d2dd088083c851a6c1c8579593370c",
}


def provision(folder):
    from huggingface_hub import hf_hub_download

    folder.mkdir(mode=0o700)
    for name in FILES:
        hf_hub_download(REPO, "ta/" + name, revision=REVISION, local_dir=folder, token=False)


def encode(line, vocab):
    text = unicodedata.normalize("NFC", line).replace("‘", "").replace("’", "")
    blank = vocab["<BLNK>"]
    ids = [blank]
    for char in text:
        if char not in vocab or char == "_":
            raise ValueError("Unsupported character in Tamil-only trial")
        ids.extend((vocab[char], blank))
    return np.array([ids], dtype=np.int64)


def prefer_retry(first, retry):
    """Choose a preview recording, not a release verdict. Keep ties and tradeoffs."""
    if not first["issues"] or not retry["issues"]:
        return bool(first["issues"])
    if set(retry["issues"]) - set(first["issues"]):
        return False
    improved = False
    for engine in ("whisper", "ctc"):
        before, after = first["metrics"][engine], retry["metrics"][engine]
        if any(after[key] and not before[key] for key in ("numbers", "possible_negation")):
            return False
        # Both takes have the same reference, so compare integer edits without rounding.
        for metric in ("wer", "cer", "ger"):
            if after[metric][0] > before[metric][0]:
                return False
            improved |= after[metric][0] < before[metric][0]
    return improved


class TamilVoice:
    def __init__(self, root, output):
        import onnxruntime as ort

        folder = root / "ta"
        for name, expected in FILES.items():
            path = folder / name
            with path.open("rb") as stream:
                if path.is_symlink() or hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError("ADA voice snapshot mismatch")
        config = json.loads((folder / "tokens.json").read_text())
        self.vocab = {c: i for i, c in enumerate(config["vocab"])}
        self.scales = np.array(config["scales"], dtype=np.float32)
        self.rate = config["sample_rate"]
        self.net = ort.InferenceSession(str(folder / "model.onnx"), providers=["CPUExecutionProvider"])
        self.holds = []
        self.count = 0
        self.results = []
        self.output = output

    def __call__(self, line):
        attempts = []
        takes = []
        for attempt in range(2):
            started = time.perf_counter()
            take = self.synthesize(line, 1.08 if attempt else 1.0)
            takes.append(take)
            generated = time.perf_counter()
            checks = verify_take(line, take)
            checks["synthesis_ms"] = round((generated - started) * 1000)
            checks["verification_ms"] = round((time.perf_counter() - generated) * 1000)
            attempts.append(checks)
            if not checks["issues"]:
                break
        selected = int(len(attempts) == 2 and prefer_retry(*attempts))
        take = takes[selected]
        checks = attempts[selected]
        checks["selected"] = True
        self.count += 1
        self.results.append(attempts)
        if checks["issues"]:
            self.holds.append(self.count)
        with zipfile.ZipFile(self.output / "takes.zip", "a") as archive:
            with io.BytesIO() as stream:
                take.export(stream, format="wav")
                archive.writestr(f"{self.count:02}.wav", stream.getvalue())
        return take + AudioSegment.silent(duration=230, frame_rate=24000)

    def synthesize(self, line, length):
        ids = encode(line, self.vocab)
        scales = self.scales.copy()
        scales[1] *= length
        samples = self.net.run(["output"], {"input": ids, "input_lengths": np.array([ids.shape[1]], np.int64),
                                            "scales": scales})[0].reshape(-1)
        if (not .3 <= len(samples)/self.rate <= 12 or not np.isfinite(samples).all()
                or not 0 < np.abs(samples).max() < 1):
            raise ValueError("Invalid, silent or clipped ADA output")
        pcm = (samples * 32767).astype("<i2").tobytes()
        return AudioSegment(pcm, sample_width=2, frame_rate=self.rate, channels=1).set_frame_rate(24000)


def verify_take(line, take):
    with io.BytesIO() as stream:
        take.export(stream, format="wav")
        wav = base64.b64encode(stream.getvalue()).decode()
    cues, other = readings(wav)
    checks = assess(line, wav, cues)
    expected, ctc = tokens(line), tokens(other)
    if expected != ctc:
        checks["issues"].append("Tamil ASR")
    checks["edits"]["CTC"] = edit_positions(expected, ctc)
    whisper = tokens(checks["transcript"])
    checks["metrics"] = measurements(expected, whisper, ctc)
    for engine, heard in (("whisper", whisper), ("ctc", ctc)):
        for flag in ("numbers", "possible_negation"):
            if checks["metrics"][engine][flag]:
                checks["issues"].append(f"{engine}: {flag}")
        for term in ("மீனா", "ரவி", "மூன்றாவது"):
            if expected.count(term) != heard.count(term):
                checks["issues"].append(f"{engine}: pilot name or ordinal")
                break
    # Measure the isolated dialogue, not the score or the added pause.
    samples = np.asarray(take.get_array_of_samples(), dtype=np.float64)
    frames = samples[:len(samples)//480*480].reshape(-1, 480)
    active = np.sqrt(np.mean(frames**2, axis=1)) > 32768 * .01
    pauses = np.diff(np.flatnonzero(active)) - 1
    checks["acoustics"] = dict(peak=checks["peak"], rms=checks["rms"],
                              longest_internal_pause_ms=int(pauses.max(initial=0)) * 20,
                              active_fraction=round(float(active.mean()), 3))
    if pauses.max(initial=0) >= 50:
        checks["issues"].append("long internal silence")
    return {key: checks[key] for key in ("sha256", "issues", "edits", "duration", "metrics", "acoustics")}


def summarize(attempts):
    selected = []
    for line in attempts:
        choice, = (take for take in line if take.get("selected"))
        selected.append(choice)
    return dict(initial=aggregate([line[0]["metrics"] for line in attempts]),
                last_attempt=aggregate([line[-1]["metrics"] for line in attempts]),
                final=aggregate([take["metrics"] for take in selected]),
                originals_kept_after_retry=sum(len(line) == 2 and bool(line[0].get("selected")) for line in attempts),
                synthesis_ms=sum(t["synthesis_ms"] for line in attempts for t in line),
                verification_ms=sum(t["verification_ms"] for line in attempts for t in line))


if __name__ == "__main__":
    provision(Path(os.environ["STUDIO_MODELS"]) / "ada")
