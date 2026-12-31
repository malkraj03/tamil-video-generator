"""Private, non-release preview recovery. Only accept the fixed rehearsal files."""
import argparse
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from checkpoint_storage import BUCKET, PREFIX, _client, store
from daily_state import _cipher, decrypt_snapshot


NAME = "private-preview.json"
FILES = ("third-bell-motion.mp4", "third-bell-motion.ta.srt", "third-bell-motion.en.srt",
         "third-bell-motion.json", "speech.json", "takes.zip")
MIB = 1024 * 1024
CHUNK = 10 * MIB
MAX_BYTES = 50 * MIB


def fetch(digest):
    if not os.getenv("STATE_ENCRYPTION_KEY") or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Missing rehearsal key or invalid reference")
    return decrypt_snapshot(PREFIX + digest.encode(), NAME)


def reserve():
    # A single listing is conservative: refuse if it cannot cover the bucket.
    listing = _client(os.environ["CHECKPOINT_STORAGE"]).list_objects_v2(Bucket=BUCKET)
    objects = listing.get("Contents", [])
    if (listing.get("IsTruncated", True)
            or sum(o["Size"] for o in objects) + 68*MIB > 750*MIB
            or sum(o["Size"] for o in objects if o["Key"].startswith(f"v1/{NAME}/")) + 68*MIB > 136*MIB):
        raise ValueError("Preview storage reservation unavailable")


def archive(folder):
    if not os.getenv("STATE_ENCRYPTION_KEY") or not os.getenv("CHECKPOINT_STORAGE"):
        raise ValueError("Dedicated preview credentials required")
    if folder.is_symlink():
        raise ValueError("Invalid preview directory")
    paths = [folder / name for name in FILES]
    if any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in paths):
        raise ValueError("Incomplete preview")
    if sum(p.stat().st_size for p in paths) > MAX_BYTES:
        raise ValueError("Preview exceeds storage limit")
    review = json.loads(paths[3].read_text())
    if review["release_eligible"] is not False or review["sha256"] != hashlib.sha256(paths[0].read_bytes()).hexdigest():
        raise ValueError("Expected an inspected, non-release preview")
    reserve()
    cipher = _cipher()
    manifest = dict(kind=NAME, revision=os.environ["GITHUB_SHA"], release_eligible=False, files={})
    for path in paths:
        data = path.read_bytes()
        chunks = [store(cipher.encrypt(data[i:i+CHUNK]), NAME)[len(PREFIX):].decode().strip()
                  for i in range(0, len(data), CHUNK)]
        manifest["files"][path.name] = dict(chunks=chunks, sha256=hashlib.sha256(data).hexdigest())
    encrypted = cipher.encrypt(json.dumps(manifest, sort_keys=True).encode())
    return store(encrypted, NAME)[len(PREFIX):].decode().strip()


def restore(digest, destination):
    manifest = json.loads(fetch(digest))
    if (manifest["kind"] != NAME or manifest["release_eligible"] is not False
            or set(manifest["files"]) != set(FILES) or destination.exists()):
        raise ValueError("Unexpected preview or occupied destination")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        staging = Path(tmp) / "preview"
        staging.mkdir(mode=0o700)
        total = 0
        for name in FILES:
            info = manifest["files"][name]
            if not 1 <= len(info["chunks"]) <= MAX_BYTES // CHUNK:
                raise ValueError("Invalid preview chunk count")
            checksum = hashlib.sha256()
            with (staging / name).open("xb") as stream:
                for part in info["chunks"]:
                    data = fetch(part)
                    total += len(data)
                    if total > MAX_BYTES or not 0 < len(data) <= CHUNK:
                        raise ValueError("Preview exceeds restore limits")
                    checksum.update(data)
                    stream.write(data)
            if checksum.hexdigest() != info["sha256"]:
                raise ValueError("Incomplete preview recovery")
        staging.rename(destination)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--restore")
    args = parser.parse_args()
    if args.restore:
        restore(args.restore, args.folder)
    else:
        print(f"::notice::Private preview reference (not approval): {archive(args.folder)}")
