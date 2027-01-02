"""Select diagnostic jobs only. No mode here authorizes a release."""
import json
import os
import subprocess


WRITING = {"creative_audition.py", "creative_rehearsal.py", "editorial_review.py", "semantic_trial.py",
           "test_creative_rehearsal.py"}
SPEECH = {"ada_trial.py", "reference_trial.py", "speech_benchmark.py", "studio_media.py", "tiny_voice.py",
          "tamil_asr_probe.py", "speech_verification.py", "tamil_delivery.py"}
VISUAL = {"pilot_motion.py", "visual_rehearsal.py", "film_art.py"}
REEL = {"reel_rehearsal.py", "motion_preview.py", "first_season.py", "render_review.py",
        "preview_archive.py"}
SHARED = {".github/workflows/creative-rehearsal.yml", "qualification_jobs.py",
          "requirements-studio.txt", "test_rehearsal_recovery.py", "hosted_pilot.py", "test_hosted_pilot.py"}


def jobs(changed, mode="auto"):
    if mode == "sandbox":
        return ["writing", "speech", "visual"]
    if mode == "full" or changed is None and mode == "auto":
        return ["writing", "motion"]
    if mode in {"speech", "visual", "writing", "motion"}:
        return [mode]
    if mode != "auto":
        raise ValueError("Unknown qualification mode")
    shared = bool(changed & SHARED)
    result = ["writing"] if shared or changed & WRITING else []
    if changed & REEL:
        result.append("motion")
    else:
        if shared or changed & SPEECH:
            result.append("speech")
        if shared or changed & VISUAL:
            result.append("visual")
    return result or ["writing", "motion"]


if __name__ == "__main__":
    changed = None
    before = os.getenv("BEFORE")
    if before:
        diff = subprocess.run(["git", "diff", "--no-renames", "--name-only", "-z", before, "HEAD"],
                              capture_output=True, check=False)
        if diff.returncode == 0:
            changed = set(os.fsdecode(diff.stdout).split("\0"))
    print("tests=" + json.dumps(jobs(changed, os.getenv("MODE") or "auto")))
