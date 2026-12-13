"""Per-worker admission limits for the unbilled Gemini Developer API project."""
import os
import threading
import time

from resilience import ContentMiss


# (requests per minute, maximum requests by this worker). Google also enforces
# project-wide limits, including use by earlier runs and other applications.
TEXT = {"gemini-3.5-flash-lite": (15, 500), "gemini-3.8-flash": (5, 20), "gemini-3.6-flash": (5, 20)}
SPEECH = {"gemini-3.8-flash-tts": (3, 10), "gemini-3.8-flash-lite-tts": (3, 10)}
_usage = {}
_lock = threading.Lock()


def enabled():
    return os.getenv("FREE_TIER_ONLY") == "true"


def reserve(model):
    if not enabled():
        return
    policy = TEXT.get(model) or SPEECH.get(model)
    if not policy:
        raise ContentMiss("Model outside free-tier allowlist")
    rpm, cap = policy
    with _lock:
        count, previous = _usage.get(model, (0, None))
        if count >= cap:
            raise ContentMiss("Worker request allowance exhausted")
        if previous is not None:
            delay = previous + 60 / rpm + .2 - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        _usage[model] = (count + 1, time.monotonic())
