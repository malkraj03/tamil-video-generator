"""Diagnostic-only Tamil CTC worker. No prompt, expected text or release decisions."""
import base64
import json
import os
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

from scripts.cloud_models import verify


REPO = "Anujgr8/wav2vec2-Tamil-large-xlsr53"
REVISION = "68236dbb4f469bf7cd29ee8f828f5ddbbb4c26bc"
FILES = {"config.json", "model.safetensors", "preprocessor_config.json", "vocab.json",
         "tokenizer_config.json", "special_tokens_map.json", "added_tokens.json"}


def second_reading(encoded, python=sys.executable):
    env = dict(PATH=os.environ["PATH"], HOME=os.environ["HOME"], HF_HUB_OFFLINE="1",
               TRANSFORMERS_OFFLINE="1", OMP_NUM_THREADS="2")
    result = subprocess.run([python, str(Path(__file__).resolve()), "read", os.environ["TAMIL_ASR_DIR"]],
                            input=encoded, text=True, capture_output=True, check=True, timeout=180, env=env)
    return json.loads(result.stdout)


def provision(folder):
    from huggingface_hub import HfApi, hf_hub_download

    info = HfApi().model_info(REPO, revision=REVISION, files_metadata=True, token=False)
    files = {item.rfilename: item for item in info.siblings if item.rfilename in FILES}
    if info.sha != REVISION or files.keys() != FILES or sum(f.size for f in files.values()) > 1_300_000_000:
        raise ValueError("Unexpected Tamil ASR snapshot")
    folder.mkdir(mode=0o700)
    for name, item in files.items():
        hf_hub_download(REPO, name, revision=REVISION, local_dir=folder, token=False)
        verify(folder / name, item)


@lru_cache(maxsize=1)
def tamil_reader(folder):
    from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

    processor = Wav2Vec2Processor.from_pretrained(folder, local_files_only=True)
    model = Wav2Vec2ForCTC.from_pretrained(folder, local_files_only=True, use_safetensors=True).eval()
    return processor, model


def transcribe(folder, audio):
    import torch

    pcm = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", "pipe:0",
                          "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         input=base64.b64decode(audio, validate=True), capture_output=True,
                         check=True, timeout=30).stdout
    samples = np.frombuffer(pcm, dtype="<f4")
    if not 0 < samples.size <= 16000 * 30 or not np.isfinite(samples).all():
        raise ValueError("Invalid test audio")
    processor, model = tamil_reader(folder)
    with torch.inference_mode():
        inputs = processor(samples, sampling_rate=16000, return_tensors="pt")
        ids = model(**inputs).logits.argmax(dim=-1)
    return processor.batch_decode(ids)[0]


if __name__ == "__main__":
    if sys.argv[1] == "provision":
        provision(Path(sys.argv[2]))
    elif sys.argv[1] == "read":
        print(json.dumps(transcribe(Path(sys.argv[2]), sys.stdin.read())))
    else:
        raise SystemExit("Expected provision or read")
