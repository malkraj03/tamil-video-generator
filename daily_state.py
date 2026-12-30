"""Small publication receipts, committed to a separate state branch on CI."""
import base64
import hashlib
import json
import os
import subprocess
from pathlib import Path

from cryptography.fernet import Fernet

from checkpoint_storage import CheckpointError, PREFIX, resolve, store


def _cipher():
    key = os.getenv("STATE_ENCRYPTION_KEY") or os.getenv("YOUTUBE_CLIENT_SECRET")
    if not key:
        raise ValueError("Missing key for private automation state")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()))


def decrypt_snapshot(snapshot, name):
    return _cipher().decrypt(resolve(snapshot, name))


def checkpoint_failure():
    repo = os.getenv("QUOTA_STATE_GIT") or os.getenv("AUTOMATION_STATE_GIT")
    if repo:
        marker = Path(repo) / ".checkpoint-unconfirmed"
        if marker.is_file():
            return "GH013" if marker.read_bytes().startswith(b"GH013:") else "CHECKPOINT_UNCONFIRMED"
    return None


def _has_references(repo):
    for snapshot in repo.glob("*.json.enc"):
        with snapshot.open("rb") as stream:
            if stream.read(len(PREFIX)) == PREFIX:
                return True
    return False


def _commit(repo, path):
    snapshot = repo / (path.name + ".enc")
    encrypted = _cipher().encrypt(path.read_bytes())
    if os.getenv("CHECKPOINT_STORAGE"):
        encrypted = store(encrypted, path.name)
    elif _has_references(repo):
        raise CheckpointError("CHECKPOINT_STORAGE missing after migration; refusing storage downgrade")
    snapshot.write_bytes(encrypted)
    git = ["git", "-C", str(repo)]
    subprocess.run([*git, "add", "--", snapshot.name], check=True)
    if subprocess.run([*git, "diff", "--cached", "--quiet"]).returncode:
        subprocess.run([*git, "commit", "-m", "Checkpoint daily publishing state",
                        "--only", "--", snapshot.name], check=True)
    push = subprocess.run([*git, "push", "origin", "HEAD:refs/heads/automation-state"],
                          capture_output=True, timeout=60)
    if push.returncode:
        if b"GH013" in push.stderr:
            raise CheckpointError("GH013: GitHub repository rules rejected the checkpoint; review push protection")
        raise CheckpointError("State branch push failed; confirm remote health and writer ownership")


def checkpoint(path, repo=None):
    repo = repo or os.getenv("AUTOMATION_STATE_GIT")
    if not repo:
        return
    repo = Path(repo)
    # Never push a later commit on top of an unconfirmed local commit.
    marker = repo / ".checkpoint-unconfirmed"
    if marker.exists():
        raise CheckpointError("Previous checkpoint unconfirmed; restore from a fresh state worktree")
    try:
        _commit(repo, path)
    except Exception as exc:
        reason = str(exc) if isinstance(exc, CheckpointError) else f"Checkpoint failed ({type(exc).__name__})"
        marker.write_text(reason)
        if os.getenv("GITHUB_ACTIONS") == "true":
            print(f"::error title=State checkpoint failed::{reason}", flush=True)
        raise CheckpointError(reason) from None


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    checkpoint(path)


if __name__ == "__main__":
    from config import STATE_DIR
    for snapshot in Path(os.environ["AUTOMATION_STATE_GIT"]).glob("*.json.enc"):
        (STATE_DIR / snapshot.stem).write_bytes(decrypt_snapshot(snapshot.read_bytes(), snapshot.stem))
