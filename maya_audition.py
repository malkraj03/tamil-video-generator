"""Offline, private Tamil dialogue audition for Apple Silicon. No release route."""
import argparse
import hashlib
import json
import re
from itertools import groupby
from pathlib import Path

import numpy as np
from pydub import AudioSegment
from pydub.silence import detect_leading_silence

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "temp" / "maya-tamil-8bit"
CODEC = ROOT / "temp" / "maya-mimi.safetensors"
REVISION = "ee18411e5f4f69dcd526b66d2b18dbb8e2f21c8e"
FILES = {
    "model.safetensors.index.json": "57a2e4c350bdb1fd640e6d91a71505f4cdd51a22b10c1d56f5725ee14687590c",
    "model.safetensors": "22a0b2b34617cb09fe95d6fb5cbeed55269845a35eb5a6692230ea08dfa1c99f",
    "backbone/tokenizer.json": "26c51f9b772f9084ed6bdeabc44b7c15397c12966bfa3e1c09b025e82f4fdbaf",
    "config.json": "a6c4963a3d8252d8eaa35074a2dfbcffb3d27a38ac7d68ff8be1b5307bce7a07",
    "voices/voices.json": "cf6a751c7a80076f872f16636860ff2756e8cad42face77256c78b3ade5316ac",
    "backbone/config.json": "104821897c76516d4a98b9849481fc50d474615fe9d14bd0a99626fb5e694633",
    "backbone/tokenizer_config.json": "b531fa1efcc8785538d9f20d40a4510b58632a35df594af1a7c96c5fe2606a3a",
}
CASTS = {"kayal-siddhant": {"female": "Kayal", "male": "Siddhant"},
         "jahnavi-vasant": {"female": "Jahnavi", "male": "Vasant"}}

# Punctuation directs phrasing. Acting notes are metadata, never spoken prompts.
# Each turn sets its own response gap and relative dialogue level.
PERFORMANCE = (
    ("recognition", "லட்சுமி... நீயா?", 250, -1),
    ("teasing disbelief", "என்னண்ணே! ஊரே என்னைப் பார்த்து ஓடுது... உங்களுக்கு மட்டும் பயமே இல்லையா?", 175, 0),
    ("deadpan", "பேய் வந்தா என்ன? பால் காரன் வந்தா என்ன? டீ போடட்டுமா?", 300, -1),
    ("mock accusation", "அந்த டீயாலதான்... நான் இன்னும் இங்க சுத்திக்கிட்டு இருக்கேன்!", 120, 1),
    ("alarm", "என்னது! என் டீயைக் குடிச்சா... இப்படியா ஆகும்?!", 265, 1.5),
    ("impatient explanation", "அட, அதில்லண்ணே! கடைசியா இங்க டீ குடிச்சப்ப, ஐம்பது ரூபாய் கொடுத்தேன். டீ பத்து ரூபாய்... மீதி நாற்பது ரூபாய் எங்கே?", 310, 0),
    ("astonishment", "அடடா! அதுக்கா இத்தனை வருஷம் காத்திருந்தே?", 180, 1),
    ("pleading", "ஆமா... இப்பவாவது கொடுங்க. என் ஆத்மா சாந்தி அடையட்டும்.", 480, -1),
    ("sheepish", "லட்சுமி... ஒரு சின்ன பிரச்சனை. இன்னைக்கும் சில்லறை இல்ல... நாளைக்கு வாம்மா.", 580, -1.5),
    ("warning", "நாளைக்கும் இதே நேரம்... உங்க வீட்டுல!", 650, 1),
)


def direction(text, index):
    mood, reading, gap, gain = PERFORMANCE[index]
    if re.sub(r"[.,!?]", "", reading) != re.sub(r"[.,!?]", "", text):
        raise ValueError("Acting direction changed the dialogue")
    return mood, reading, gap, gain


def turns(lines):
    for speaker, group in groupby(lines, key=lambda row: row[0]):
        rows = list(group)
        yield speaker, " ".join(row[1] for row in rows), rows[-1][3]


def synthesize(model, voice, text, *, max_seconds=12):
    result, = model.generate(text, voice=voice, lang_code="ta", normalize=False,
                             stream=False, max_tokens=320)
    pcm = np.asarray(result.audio, dtype=np.float32)
    peak = float(np.max(np.abs(pcm), initial=0))
    if (result.token_count >= 320 or result.sample_rate != 24000 or pcm.ndim != 1
            or not 7200 <= pcm.size <= 24000*max_seconds or not np.isfinite(pcm).all()
            or peak <= .001):
        raise ValueError(f"Invalid or truncated take for {voice}: {pcm.size} samples, peak {peak}")
    # Mimi emits floating-point samples. Leave headroom before conversion to integer PCM.
    scaled = pcm * min(1, .85 / peak)
    return AudioSegment((scaled * 32767).astype("<i2").tobytes(), sample_width=2, frame_rate=24000, channels=1), peak


def audition(model, folder, cast, lines, *, expressive=False):
    import mlx.core as mx

    folder.mkdir()
    mix = AudioSegment.silent(120, 24000)
    records = []
    for i, (speaker, text, pause) in enumerate(turns(lines)):
        voice = CASTS[cast][speaker]
        mx.random.seed(310+i)
        mood, reading, pause, gain = direction(text, i) if expressive else ("neutral", text, pause, 0)
        take, peak = synthesize(model, voice, reading)
        if expressive:
            # Count quiet tails toward the response gap without cutting breaths.
            tail = detect_leading_silence(take.reverse(), silence_threshold=-48, chunk_size=5)
            pause = max(0, pause-tail)
        path = folder / f"{i:02d}.wav"
        with take.export(path, format="wav"):
            pass
        records.append(dict(voice=voice, text=text, reading=reading, mood=mood, gap_ms=pause,
                            start_ms=len(mix), duration_ms=len(take), float_peak=peak,
                            sha256=hashlib.sha256(path.read_bytes()).hexdigest(), seed=310+i))
        # Only match playback level. Preserve original pitch, pauses and speaking rate.
        mix += take.apply_gain(min(-20+gain-take.dBFS, -3-take.max_dBFS)) + AudioSegment.silent(pause, 24000)
        print(voice, len(take), text, flush=True)
    with mix.export(folder / "dialogue.wav", format="wav"):
        pass
    report = dict(model="aruntemme/maya2-native-mlx-8bit", revision=REVISION,
                  release_eligible=False, turns=records, duration_ms=len(mix))
    (folder / "audition.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))


def load_offline(folder, codec_path):
    from mlx_audio.codec.models.mimi.mimi import Mimi, mimi_202407
    from mlx_audio.tts.utils import load

    for name, expected in FILES.items():
        with (folder / name).open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != expected:
                raise ValueError("Unexpected model file: " + name)
    with codec_path.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != "09b782f0629851a271227fb9d36db65c041790365f11bbe5d3d59369cf863f50":
            raise ValueError("Unexpected Mimi codec")
    model = load(str(folder))
    # Avoid the framework's implicit network lookup of the latest codec.
    codec = Mimi(mimi_202407(32))
    codec.load_pytorch_weights(str(codec_path), strict=True)
    codec.eval()
    model._codec = codec
    return model


def main():
    from tea_dialogue import LINES

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--cast", choices=CASTS)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--expressive", action="store_true")
    args = parser.parse_args()
    model = load_offline(MODEL, CODEC)
    args.folder.mkdir(exist_ok=False)
    for cast in [args.cast] if args.cast else CASTS:
        audition(model, args.folder / cast, cast, LINES if args.full else LINES[:7], expressive=args.expressive)


if __name__ == "__main__":
    main()
