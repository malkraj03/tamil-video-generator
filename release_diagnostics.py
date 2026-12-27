"""Small, staging-only diagnostic records, separate from release bundles."""
import json
import os
import re
from pathlib import Path
from uuid import uuid4


def safe_text(text):
    if re.search(r"(?i)https?:|www\.|@|[=&/\\]|token|secret|password|api.?key|[a-z0-9_-]{24,}", text):
        return "[redacted]"
    return " ".join(text.split())[:240]


def record(decision, **fields):
    if os.getenv("DRY_RUN") != "true" or os.getenv("GITHUB_ACTIONS") != "true":
        return
    path = Path("temp/staging-diagnostics")
    path.mkdir(parents=True, exist_ok=True)
    data = dict(decision=decision, destination=fields.pop("destination", os.getenv("PRODUCTION_FORMAT")),
                run_id=os.getenv("GITHUB_RUN_ID"), revision=os.getenv("GITHUB_SHA", "")[:12], **fields)
    (path / f"{uuid4().hex}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
