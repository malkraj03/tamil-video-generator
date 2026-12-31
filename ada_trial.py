"""Offline test voice only: ADA-TTS Tamil by abishek-aiml, CC BY 4.0."""
import base64
import hashlib
import io
import json
import os
import sys
import unicodedata
from pathlib import Path

import numpy as np
from pydub import AudioSegment

from speech_rehearsal import assess, worker
from speech_verification import tokens
from tamil_asr_probe import second_reading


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
    def __init__(self, root):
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

    def __call__(self, line):
        ids = encode(line, self.vocab)
        samples = self.net.run(["output"], {"input": ids, "input_lengths": np.array([ids.shape[1]], np.int64),
                                            "scales": self.scales})[0].reshape(-1)
        if (not .3 <= len(samples)/self.rate <= 12 or not np.isfinite(samples).all()
                or not 0 < np.abs(samples).max() < 1):
            raise ValueError("Invalid, silent or clipped ADA output")
        pcm = (samples * 32767).astype("<i2").tobytes()
        take = AudioSegment(pcm, sample_width=2, frame_rate=self.rate, channels=1).set_frame_rate(24000)
        with io.BytesIO() as stream:
            take.export(stream, format="wav")
            wav = base64.b64encode(stream.getvalue()).decode()
        cues = worker(sys.executable, role="asr", model="whisper-ta", audio=wav)
        checks = assess(line, wav, json.loads(cues))
        if tokens(second_reading(wav)) != tokens(line):
            checks["issues"].append("Tamil ASR")
        self.count += 1
        if checks["issues"]:
            self.holds.append(self.count)
            print(f"::notice::ADA line {self.count} held: {', '.join(checks['issues'])}", flush=True)
        return take + AudioSegment.silent(duration=230, frame_rate=24000)


if __name__ == "__main__":
    provision(Path(os.environ["STUDIO_MODELS"]) / "ada")
