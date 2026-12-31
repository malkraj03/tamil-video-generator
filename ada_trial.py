"""Offline test voice only: ADA-TTS Tamil by abishek-aiml, CC BY 4.0."""
import base64
import hashlib
import io
import json
import os
import unicodedata
import zipfile
from pathlib import Path

import numpy as np
from pydub import AudioSegment

from reference_trial import measurements, readings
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
        for attempt in range(2):
            take = self.synthesize(line, 1.08 if attempt else 1.0)
            checks = verify_take(line, take)
            attempts.append(checks)
            if not checks["issues"]:
                break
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
    checks["metrics"] = measurements(expected, tokens(checks["transcript"]), ctc)
    return {key: checks[key] for key in ("sha256", "issues", "edits", "duration", "metrics")}


if __name__ == "__main__":
    provision(Path(os.environ["STUDIO_MODELS"]) / "ada")
