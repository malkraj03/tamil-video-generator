"""Isolated offline media worker. Model directories are provisioned, not downloaded."""
import base64
import hashlib
import io
import importlib.util
import json
import os
import subprocess
import sys
from contextlib import redirect_stdout
from functools import lru_cache
from pathlib import Path

from tamil_delivery import DEMONSTRATOR, direction, reading


def maya_speech(model, job):
    import mlx.core as mx
    from maya_audition import load_offline, synthesize

    try:
        actor = load_offline(model, model.parent / "maya-mimi.safetensors")
        if job.get("probe"):
            return "ready"
        speaker, text = job["speaker"], job["text"]
        if speaker not in ("Jahnavi", "Vasant") or not text.strip():
            raise ValueError("Unknown performer or empty line")
        # Maya consumes punctuation, not English acting instructions.
        if job.get("mood"):
            text = reading(text, job["mood"])
        seed = hashlib.sha256(json.dumps([speaker, text, job.get("pickup", False)]).encode()).digest()
        mx.random.seed(int.from_bytes(seed[:4], "big"))
        take, _ = synthesize(actor, speaker, text, max_seconds=24)
        with take.export(format="wav") as wav:
            return base64.b64encode(wav.read()).decode()
    except ValueError as exc:
        raise SystemExit(42) from exc


def mlx_transcribe(model, job):
    import mlx_whisper

    for name, expected in (("config.json", "538e24557b8f9bc504700add5e7bbe32087c2353001ff563e64772ad4398671a"),
                           ("weights.npz", "862bbc832b05f3f4ec19dd632b701d61a6d3f5c7906360a10d72a79870642a80")):
        with (model / name).open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != expected:
                raise SystemExit(42)
    if (model / "weights.safetensors").exists():
        raise SystemExit(42)
    if job.get("probe"):
        return "ready"
    result = mlx_whisper.transcribe(decode_speech(job["audio"]), path_or_hf_repo=str(model),
                                     language="ta", temperature=0.0, word_timestamps=True,
                                     condition_on_previous_text=False, verbose=None)
    cues = []
    for segment in result["segments"]:
        words = segment.get("words", [])
        if not words and segment["text"].strip():
            raise SystemExit(42)
        for i in range(0, len(words), 4):
            chunk = words[i:i+4]
            cues.append(dict(start=chunk[0]["start"], end=chunk[-1]["end"],
                             text="".join(w["word"] for w in chunk).strip(), en=None))
    return json.dumps(cues, ensure_ascii=False)


def pcm_headroom(samples):
    """Reduce hot float output before conversion to PCM; never amplify near-silence."""
    import numpy as np

    if samples.ndim != 1 or not samples.size or not np.isfinite(samples).all():
        raise ValueError("Invalid mono speech samples")
    peak = float(np.max(np.abs(samples)))
    if peak <= .001:
        raise ValueError("Silent speech samples")
    return samples * min(1., .85 / peak)


def speech(model, job):
    import soundfile
    import torch
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer

    device = "cuda" if torch.cuda.is_available() else "cpu"
    actor = ParlerTTSForConditionalGeneration.from_pretrained(model, local_files_only=True).to(device).eval()
    words = AutoTokenizer.from_pretrained(model, local_files_only=True)
    style_tokenizer = AutoTokenizer.from_pretrained(model / "description", local_files_only=True)
    description = job["style"]
    if job.get("mood"):
        delivery = DEMONSTRATOR if job.get("explainer") else "Conversational Tamil, connected phrases with varied pace and pitch. "
        description = delivery + direction(job["mood"]) + " Close microphone, quiet studio."
        if job.get("pickup"):
            description += " Slightly slower, with distinct consonants."
    style = style_tokenizer(job["speaker"] + ". " + description, return_tensors="pt").to(device)
    line = words(job["text"], return_tensors="pt").to(device)
    with torch.inference_mode():
        output = actor.generate(input_ids=style.input_ids, attention_mask=style.attention_mask,
                                prompt_input_ids=line.input_ids, prompt_attention_mask=line.attention_mask)
    wav = io.BytesIO()
    soundfile.write(wav, pcm_headroom(output.cpu().float().numpy().squeeze()),
                    actor.config.sampling_rate, format="WAV")
    return base64.b64encode(wav.getvalue()).decode()


@lru_cache(maxsize=1)
def whisper_reader(model, cpu_threads=0):
    from faster_whisper import WhisperModel

    return WhisperModel(str(model), local_files_only=True, cpu_threads=cpu_threads)


def decode_speech(audio, timeout=120):
    import numpy as np

    # Feed Whisper its native 16 kHz waveform. This also avoids the PyAV 19
    # metadata_errors incompatibility in faster-whisper's file decoder.
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", "pipe:0",
                          "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "f32le", "pipe:1"],
                         input=base64.b64decode(audio, validate=True), capture_output=True,
                         check=True, timeout=timeout).stdout
    samples = np.frombuffer(raw, dtype="<f4")
    if not samples.size or not np.isfinite(samples).all():
        raise ValueError("Invalid speech samples")
    return samples


def transcribe(model, job):
    return json.dumps(whisper_cues(model, decode_speech(job["audio"])), ensure_ascii=False)


def whisper_cues(model, samples, cpu_threads=0):
    recognizer = whisper_reader(model, cpu_threads)
    segments, _ = recognizer.transcribe(samples, language="ta",
                                       beam_size=5, word_timestamps=True, condition_on_previous_text=False)
    cues = []
    for segment in segments:
        words = segment.words or []
        if not words:
            raise ValueError("Missing spoken word timestamps")
        for i in range(0, len(words), 4):
            chunk = words[i:i+4]
            cues.append(dict(start=chunk[0].start, end=chunk[-1].end,
                             text="".join(w.word for w in chunk).strip(), en=None))
    # The existing caption pipeline translates only after transcript agreement.
    return cues


def review(model, job):
    from qwen_omni_utils import process_mm_info
    from transformers import Qwen2_5OmniForConditionalGeneration, Qwen2_5OmniProcessor

    processor = Qwen2_5OmniProcessor.from_pretrained(model, local_files_only=True)
    reviewer = Qwen2_5OmniForConditionalGeneration.from_pretrained(
        model, local_files_only=True, torch_dtype="auto", device_map="auto").eval()
    content = [{"type": "video", "video": job["video"]}]
    content.extend({"type": "image", "image": "data:image/jpeg;base64," + image} for image in job["images"])
    content.append({"type": "text", "text": job["prompt"]})
    chat = [{"role": "user", "content": content}]
    text = processor.apply_chat_template(chat, add_generation_prompt=True, tokenize=False)
    audio, images, videos = process_mm_info(chat, use_audio_in_video=True)
    if audio is None or videos is None or not len(audio) or not len(videos):
        raise SystemExit(42)
    inputs = processor(text=text, audio=audio, images=images, videos=videos,
                       return_tensors="pt", padding=True, use_audio_in_video=True)
    inputs = inputs.to(reviewer.device).to(reviewer.dtype)
    length = inputs.input_ids.shape[1]
    if length + 4096 > reviewer.config.thinker_config.text_config.max_position_embeddings:
        raise SystemExit(42)
    result = reviewer.generate(**inputs, use_audio_in_video=True, return_audio=False,
                               thinker_max_new_tokens=4096, thinker_do_sample=False)
    return processor.batch_decode(result[:, length:], skip_special_tokens=True)[0]


if __name__ == "__main__":
    job = json.load(sys.stdin)
    root = Path(os.environ["STUDIO_MODELS"]).resolve(strict=True)
    model = (root / job["model"]).resolve(strict=True)
    if not model.is_relative_to(root):
        raise ValueError("Unknown model directory")
    adapter = {("speech", "maya-tamil-8bit"): maya_speech,
               ("asr", "ta-audition-asr"): mlx_transcribe}.get((job["role"], job["model"]))
    if adapter:
        with redirect_stdout(sys.stderr):
            response = adapter(model, job)
        print(json.dumps({"response": response}))
        sys.exit(0)
    if job.get("probe"):
        packages = {"speech": ("torch", "transformers", "soundfile", "parler_tts"),
                    "asr": ("faster_whisper", "av"),
                    "av_review": ("torch", "transformers", "accelerate", "qwen_omni_utils")}
        role = job["role"]
        ready = (all(importlib.util.find_spec(pkg) for pkg in packages[role])
                 and (model / "config.json").is_file()
                 and any(f.is_file() and f.stat().st_size for ext in ("*.bin", "*.safetensors") for f in model.glob(ext))
                 and (role != "speech" or (model / "description").is_dir()))
        print(json.dumps({"response": "ready" if ready else "missing"}))
        sys.exit(0)
    handler = {"speech": speech, "asr": transcribe, "av_review": review}[job["role"]]
    print(json.dumps({"response": handler(model, job)}))
