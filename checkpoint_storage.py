"""Immutable encrypted state objects. Git is the only committed head."""
import hashlib
import json
import os
import re
from functools import lru_cache

import boto3
from botocore.config import Config


BUCKET = "automation-state"
PREFIX = b"checkpoint:supabase:v1:"


class CheckpointError(RuntimeError):
    """Only fixed, non-sensitive messages may be shown in Actions."""


@lru_cache(maxsize=1)
def _client(settings):
    try:
        cfg = json.loads(settings)
        if (cfg["plan"] != "free" or cfg["private_bucket"] is not True
                or cfg["dedicated_project"] is not True
                or not re.fullmatch("[a-z0-9]{20}", cfg["project_ref"])
                or not re.fullmatch("[a-z]{2}-[a-z]+-[0-9]+", cfg["region"])
                or not all(isinstance(cfg[k], str) and cfg[k].strip()
                           for k in ("access_key_id", "secret_access_key"))):
            raise ValueError
        return boto3.client("s3", region_name=cfg["region"],
            endpoint_url=f"https://{cfg['project_ref']}.storage.supabase.co/storage/v1/s3",
            aws_access_key_id=cfg["access_key_id"], aws_secret_access_key=cfg["secret_access_key"],
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                          retries={"total_max_attempts": 3, "mode": "standard"},
                          connect_timeout=5, read_timeout=20, request_checksum_calculation="when_required"))
    except Exception:
        raise CheckpointError("Check CHECKPOINT_STORAGE: dedicated free project and private bucket required") from None


def _key(name, digest):
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+\.json", name):
        raise CheckpointError("Invalid checkpoint name")
    return f"v1/{name}/{digest}"


def resolve(snapshot, name):
    if not snapshot.startswith(PREFIX):
        return snapshot  # Legacy Fernet token; the caller still authenticates it.
    digest = snapshot[len(PREFIX):].strip()
    if not re.fullmatch(b"[0-9a-f]{64}", digest):
        raise CheckpointError("Malformed checkpoint reference")
    client = _client(os.getenv("CHECKPOINT_STORAGE", ""))
    try:
        result = client.get_object(Bucket=BUCKET, Key=_key(name, digest.decode()))
        with result["Body"] as body:
            encrypted = body.read()
    except Exception:
        raise CheckpointError("Checkpoint object unavailable; restore access to the confirmed object") from None
    if hashlib.sha256(encrypted).hexdigest().encode() != digest:
        raise CheckpointError("Checkpoint object failed digest verification")
    return encrypted


def store(encrypted, name):
    client = _client(os.getenv("CHECKPOINT_STORAGE", ""))
    digest = hashlib.sha256(encrypted).hexdigest()
    ref = PREFIX + digest.encode() + b"\n"
    try:
        client.put_object(Bucket=BUCKET, Key=_key(name, digest), Body=encrypted,
                          ContentType="application/octet-stream")
    except Exception:
        raise CheckpointError("Checkpoint upload failed; check private storage access and free limits") from None
    # Do not advance Git on an upload acknowledgement alone.
    resolve(ref, name)
    return ref
