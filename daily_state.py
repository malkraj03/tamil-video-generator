"""Small publication receipts, committed to a separate state branch on CI."""
import json
import os
import subprocess
import base64
import hashlib
from pathlib import Path

from cryptography.fernet import Fernet


def _cipher():
    key = os.getenv("STATE_ENCRYPTION_KEY") or os.getenv("YOUTUBE_CLIENT_SECRET")
    if not key:
        raise ValueError("Missing key for private automation state")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()))


def checkpoint(path, repo=None):
    repo = repo or os.getenv("AUTOMATION_STATE_GIT")
    if not repo:
        return
    repo = Path(repo)
    snapshot = repo / (path.name + ".enc")
    snapshot.write_bytes(_cipher().encrypt(path.read_bytes()))
    git = ["git", "-C", str(repo)]
    subprocess.run([*git, "add", "--", snapshot.name], check=True)
    if subprocess.run([*git, "diff", "--cached", "--quiet"]).returncode:
        subprocess.run([*git, "commit", "-m", "Checkpoint daily publishing state"], check=True)
    subprocess.run([*git, "push", "origin", "HEAD:refs/heads/automation-state"], check=True, timeout=60)


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    checkpoint(path)


if __name__ == "__main__":
    from config import STATE_DIR
    for snapshot in Path(os.environ["AUTOMATION_STATE_GIT"]).glob("*.json.enc"):
        (STATE_DIR / snapshot.stem).write_bytes(_cipher().decrypt(snapshot.read_bytes()))
