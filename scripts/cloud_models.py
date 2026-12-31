"""Provision immutable media snapshots on a writable cloud model volume, not the runner."""
import argparse
import hashlib
import os
import re
from pathlib import Path


TOKENIZERS = {"tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "spiece.model"}
SNAPSHOTS = {
    "indic-parler": ("ai4bharat/indic-parler-tts", "660bc53c64ae83150613264111708a0465211237"),
    "description": ("google/flan-t5-large", "0613663d0d48ea86ba8cb3d7a44f0f65dc596a2a"),
    "whisper-ta": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"),
    "omni-av": ("Qwen/Qwen2.5-Omni-7B", "ae9e1690543ffd5c0221dc27f79834d0294cba00"),
}


def verify(path, item):
    if path.is_symlink() or path.stat().st_size != item.size:
        raise ValueError("Unexpected file size or link: " + path.name)
    with path.open("rb") as stream:
        if item.lfs:
            matches = hashlib.file_digest(stream, "sha256").hexdigest() == item.lfs.sha256
        else:
            # Hub metadata identifies ordinary files by their Git blob ID.
            digest = hashlib.sha1(f"blob {item.size}\0".encode(), usedforsecurity=False)
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
            matches = digest.hexdigest() == item.blob_id
    if not matches:
        raise ValueError("Model integrity mismatch: " + path.name)


def snapshot(role, dest):
    from huggingface_hub import HfApi, hf_hub_download

    repo, revision = SNAPSHOTS[role]
    info = HfApi(endpoint="https://huggingface.co").model_info(repo, revision=revision, files_metadata=True)
    if info.sha != revision:
        raise ValueError("Unexpected model revision")
    files = set()
    for item in info.siblings:
        name = item.rfilename
        if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", name):
            continue
        if role == "description":
            if name not in TOKENIZERS:
                continue
        elif not (name.endswith((".json", ".safetensors", ".model", ".txt"))
                  or name in ("model.bin", "spk_dict.pt", "LICENSE", "README.md")):
            continue
        hf_hub_download(repo, name, revision=revision, local_dir=dest, endpoint="https://huggingface.co")
        verify(dest / name, item)
        files.add(name)
    if "tokenizer.json" not in files or (role != "description" and (
            "config.json" not in files or not any(n.endswith((".safetensors", ".bin")) for n in files))):
        raise ValueError("Incomplete model: " + role)


def install(root, role):
    target = root / role
    if target.exists() or target.is_symlink():
        raise FileExistsError("Use a fresh volume for model changes")
    staging = root / ("." + role + ".partial")
    staging.mkdir(mode=0o700)
    snapshot(role, staging)
    if role == "indic-parler":
        snapshot("description", staging / "description")
    staging.rename(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["indic-parler", "whisper-ta", "omni-av"])
    args = parser.parse_args()
    root = Path(os.environ["STUDIO_MODELS"])
    if not root.is_absolute() or not root.is_dir() or os.getenv("CLOUD_ZERO_COST_CONFIRMED") != "true":
        parser.error("Require a cloud model mount and confirmed zero-cost capacity")
    try:
        install(root, args.role)
    except Exception as exc:
        raise SystemExit(f"Model installation withheld ({type(exc).__name__}); inspect the partial directory") from None
    print("Verified", args.role, SNAPSHOTS[args.role][1], "(not production qualification)")
