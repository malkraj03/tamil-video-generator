"""
Quality Control - automated checks before publishing a video.

Returns a pass/fail verdict with reasons.  If QC fails the pipeline
must NOT publish the video.
"""

import logging
import json
import subprocess
import math
from pathlib import Path
from typing import List, Tuple

from pydub import AudioSegment

from config import LONG_OUTRO_SECONDS, QC_MAX_FILE_SIZE_MB, QC_MIN_FILE_SIZE_MB, VIDEO_MIN_DURATION_SECS, VIDEO_MAX_DURATION_SECS

logger = logging.getLogger(__name__)
MASTER_PEAK = -4.6  # Leave headroom for AAC and band-limited mono playback.


def master_video_audio(video_path: Path) -> dict:
    """Normalize listening volume and true-peak headroom while preserving pictures."""
    video_path = Path(video_path)
    def measure(path):
        process = subprocess.run([
            "ffmpeg", "-hide_banner", "-i", str(path), "-vn", "-af",
            f"loudnorm=I=-15:TP={MASTER_PEAK}:LRA=11:print_format=json", "-f", "null", "-"
        ], capture_output=True, text=True, check=True, timeout=300)
        return json.JSONDecoder().raw_decode(process.stderr[process.stderr.rfind("{"):])[0]

    before = measure(video_path)
    loudness, peak = float(before["input_i"]), float(before["input_tp"])
    if not math.isfinite(loudness) or not math.isfinite(peak):
        raise ValueError("Final mix is silent or cannot be measured")
    # AAC encoding can introduce inter-sample overshoot; retain extra margin.
    gain = min(-15.0 - loudness, MASTER_PEAK - peak)
    needs_peak_control = loudness + gain < -16
    audio_filter = f"volume={gain:.3f}dB"
    if needs_peak_control:
        # A peak alone must not force an otherwise quiet voice to stay inaudible.
        # The measured second pass limits peaks while retaining normal speech dynamics.
        audio_filter = (
            f"loudnorm=I=-15:TP={MASTER_PEAK}:LRA=11:"
            f"measured_I={before['input_i']}:measured_TP={before['input_tp']}:"
            f"measured_LRA={before['input_lra']}:measured_thresh={before['input_thresh']}:"
            f"offset={before['target_offset']}:linear=true"
        )
    temporary = video_path.with_name(video_path.stem + "_mastered.mp4")
    if abs(gain) > .5 or needs_peak_control:
        try:
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video_path),
                "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy",
                "-af", audio_filter, "-c:a", "aac", "-b:a", "192k",
                "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(temporary),
            ], check=True, timeout=300)
            after = measure(temporary)
            if not (-16 <= float(after["input_i"]) <= -14 and float(after["input_tp"]) <= -1):
                raise ValueError("Mastered AAC misses loudness or true-peak target")
            temporary.replace(video_path)
        finally:
            temporary.unlink(missing_ok=True)
    else:
        after = before
    report = {
        "before": before, "after": after,
        "method": "two_pass_loudness" if needs_peak_control else "constant_gain",
        "gain_db": None if needs_peak_control else round(gain, 3),
    }
    video_path.with_suffix(".audio.json").write_text(json.dumps(report, indent=2))
    return report


def run_qc(
    video_path: Path,
    audio_path: Path,
    thumbnail_path: Path,
    title: str,
    description: str,
) -> Tuple[bool, List[str]]:
    """
    Run quality-control checks on the finished video.

    Returns:
        (passed: bool, issues: list[str])
    """
    issues: List[str] = []

    # 1. Video file exists and has reasonable size
    if not video_path.exists():
        issues.append("Video file does not exist")
    else:
        size_mb = video_path.stat().st_size / (1024 * 1024)
        if size_mb < QC_MIN_FILE_SIZE_MB:
            issues.append(f"Video too small ({size_mb:.1f} MB < {QC_MIN_FILE_SIZE_MB} MB)")
        if size_mb > QC_MAX_FILE_SIZE_MB:
            issues.append(f"Video too large ({size_mb:.1f} MB > {QC_MAX_FILE_SIZE_MB} MB)")

    # 2. Audio duration check (proxy for video duration)
    try:
        result = subprocess.run([
            "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(video_path)
        ], capture_output=True, text=True, check=True, timeout=30)
        streams = json.loads(result.stdout)["streams"]
        video = next(s for s in streams if s["codec_type"] == "video")
        audio = next(s for s in streams if s["codec_type"] == "audio")
        vd, ad = float(video["duration"]), float(audio["duration"])
        if not VIDEO_MIN_DURATION_SECS <= vd <= VIDEO_MAX_DURATION_SECS:
            issues.append(f"Video duration {vd:.1f}s is outside {VIDEO_MIN_DURATION_SECS}–{VIDEO_MAX_DURATION_SECS}s")
        if abs(vd - ad) > .25:
            issues.append(f"Audio/video duration mismatch: video={vd:.2f}s audio={ad:.2f}s")
    except Exception as exc:
        issues.append(f"Cannot validate media streams: {type(exc).__name__}")
    if not audio_path.exists():
        issues.append("Combined audio file does not exist")
    else:
        try:
            dur = len(AudioSegment.from_file(str(audio_path))) / 1000.0
            if not VIDEO_MIN_DURATION_SECS <= dur + LONG_OUTRO_SECONDS <= VIDEO_MAX_DURATION_SECS:
                issues.append(
                    f"Narration plus outro outside duration target ({dur + LONG_OUTRO_SECONDS:.0f}s)"
                )
        except Exception as e:
            issues.append(f"Cannot read audio: {e}")

    # 3. Thumbnail exists
    if not thumbnail_path.exists():
        issues.append("Thumbnail file does not exist")

    # 4. Title and description are non-empty
    if not title or len(title.strip()) < 10:
        issues.append("Title is missing or too short")
    if not description or len(description.strip()) < 30:
        issues.append("Description is missing or too short")

    passed = len(issues) == 0
    if passed:
        logger.info("QC PASSED")
    else:
        for issue in issues:
            logger.warning(f"QC FAIL: {issue}")
    return passed, issues
