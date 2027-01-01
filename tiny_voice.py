"""Tamil-only audition: sulabhkatiyar Indic Tiny TTS / AI4Bharat Rasa (CC BY 4.0).

Only the fixed, already normalized benchmark sentences are supported. No Hub code.
"""
import hashlib
import json
import unicodedata

import numpy as np
from pydub import AudioSegment


REPO = "sulabhkatiyar/indic-tiny-tts-tamil"
REVISION = "17681b67fe591d4594a9d2da2efe116ce49575fd"
FILES = {
    "config.json": "d113ecb455b9936654f48e73553a267048944f9999437316322c834a87be14c8",
    "onnx/text_encoder.onnx": "913df02b6f584c6725ee74c955d7c55544ae5aab62bf66e3f8eb422612f41b67",
    "onnx/flow_decoder.onnx": "0cd773b1069dae3a79b9925026a9529a2bb2c4277f219ff76d469a7fcab1eabe",
    "onnx/vocoder.onnx": "44d36238a761750447038895ab194e2378f6f4ba2c2d089a4766fa52810ef353",
}


def provision(root):
    from huggingface_hub import hf_hub_download

    for name in FILES:
        hf_hub_download(REPO, name, revision=REVISION, local_dir=root, token=False)


def waveform(real, imaginary):
    # Vocos returns a centered 1024-point STFT with a 256-sample hop.
    window = np.hanning(1025)[:-1]
    frames = np.fft.irfft(real + 1j * imaginary, n=1024, axis=0).T
    audio = np.zeros(1024 + 256 * (len(frames) - 1))
    weight = np.zeros_like(audio)
    for i, frame in enumerate(frames):
        region = slice(i * 256, i * 256 + 1024)
        audio[region] += frame * window
        weight[region] += window**2
    pcm = audio[512:-512] / weight[512:-512]
    if not 7200 <= pcm.size <= 288000 or not np.isfinite(pcm).all() or not 0 < np.abs(pcm).max() < 1:
        raise ValueError("Invalid, silent or clipped Tiny output")
    return AudioSegment((pcm * 32767).astype("<i2").tobytes(), sample_width=2, frame_rate=24000, channels=1)


class TinyVoice:
    def __init__(self, root):
        import onnxruntime as ort

        for name, digest in FILES.items():
            path = root / name
            with path.open("rb") as stream:
                if path.is_symlink() or hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError("Unexpected Indic Tiny Tamil snapshot")
        self.cfg = json.loads((root / "config.json").read_text())
        self.vocab = {symbol: i for i, symbol in enumerate(self.cfg["vocab"]["symbols"])}
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.models = {name: ort.InferenceSession(str(root / "onnx" / f"{name}.onnx"),
                                                  sess_options=options, providers=["CPUExecutionProvider"])
                       for name in ("text_encoder", "flow_decoder", "vocoder")}

    def synthesize(self, text, voice, *, pickup=False):
        text = unicodedata.normalize("NFC", text)
        if not 1 <= len(text) <= 128 or any("c:" + c not in self.vocab for c in text):
            raise ValueError("Unsupported Tiny Tamil fixture")
        tokens = np.zeros((1, len(text)*2 + 1), dtype=np.int64)
        tokens[0, 1::2] = [self.vocab["c:" + c] for c in text]
        ids, settings = self.cfg["ids"], self.cfg["synthesis"]
        speaker = self.cfg["voices"][voice]
        inputs = {"token_lengths": tokens.size, "language": ids["language"],
                  "speaker": ids["speakers"][speaker], "style": ids["styles"][settings["style"]]}
        feed = {key: np.array([value], dtype=np.int64) for key, value in inputs.items()}
        mu, log_duration, condition = self.models["text_encoder"].run(None, dict(tokens=tokens, **feed))
        durations = np.ceil(np.exp(log_duration[0, 0])) * np.float32(settings["length_scale"][speaker])
        if pickup:
            durations *= np.float32(1.08)
        ends = durations.cumsum(dtype=np.float64).astype(np.float32)
        if not 1 <= ends[-1] <= 1125:
            raise ValueError("Invalid Tiny frame count")
        length = int(ends[-1])
        positions = np.arange(length + length % 2)
        mask = (positions < length).astype(np.float32)[None, None, :]
        aligned = np.take(mu, np.searchsorted(ends, positions, side="right"), axis=2, mode="clip") * mask
        noise = np.random.default_rng(42).standard_normal(aligned.shape, dtype=np.float32)
        state = noise * np.float32(settings["temperature"])
        steps = settings["n_timesteps"]
        for step in range(steps):
            feed = dict(x=state, mask=mask, mu=aligned, t=np.array([step / steps], np.float32), cond=condition)
            state += self.models["flow_decoder"].run(None, feed)[0] / steps
        mean, std = self.cfg["mel_stats"]
        mel = state[:, :, :length] * np.float32(std) + np.float32(mean)
        real, imaginary = self.models["vocoder"].run(None, {"mel": mel})
        return waveform(real[0], imaginary[0])
