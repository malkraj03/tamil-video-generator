"""Review the final audio and picture, never a storyboard in lieu of the export."""
import base64
import hashlib
import json
import logging
import math
import re
import subprocess
import time
from contextlib import contextmanager, nullcontext
from fractions import Fraction
from pathlib import Path

import numpy as np
import studio_ai

import config
from gemini_engine import GeminiEngine, _clean_json, _generate_with_retry
from resilience import RejectedOutput, RoutesExhausted, WaitingForProvider, classify
from production_budget import BudgetHold, CREATIVE, before_upload
from speech_verification import spoken_tokens

DIMENSIONS = ("visual_quality", "scene_consistency", "character_consistency", "voice_naturalness",
              "pronunciation", "dialogue_clarity", "music_relevance", "sound_balance", "subtitles",
              "editing", "emotional_value", "platform_suitability")

ILLUSTRATION_REVIEW = (
    "For these vertical animations review every narrated scene for visual storytelling on mute. "
    "Under visual_quality identify a timed physical action and its visible consequence; check active "
    "subject motion independent of text, idle loops and camera movement. Require crafted, layered "
    "illustration with readable poses, coherent shading, convincing contact, depth and environment "
    "appropriate to the topic. Under scene_consistency track a specific clue or mechanism across cuts, "
    "including object state, screen direction and cause before effect. Check factual depictions against "
    "the cited notes. Under character_consistency check anatomy, age, clothing, gestures and gaze. "
    "Report ANY generic stock substitute, slideshow, crude placeholder shapes, repeated gesture, frozen "
    "demonstration, disappearing prop, confusing payoff or misleading animation as a timed defect even "
    "if the narration explains it. Ignore incidental movement like a star twinkle. Judge the export, "
    "not the ambition of the shot plan. Never claim comparison with a reference film you did not see."
)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def streams(path):
    data = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
        "-of", "json", str(path)], timeout=30))["streams"]
    return next(s for s in data if s["codec_type"] == "video"), next(s for s in data if s["codec_type"] == "audio")


def check_encoding(path, role):
    video, audio = streams(path)
    size = (video["width"], video["height"])
    sizes = ((1920, 1080), (3840, 2160)) if role == "long" else ((1080, 1920),)
    duration = float(video["duration"])
    limits = {"long": (config.VIDEO_MIN_DURATION_SECS, config.VIDEO_MAX_DURATION_SECS),
              "short": (config.SHORT_MIN_SECS, config.SHORT_MAX_SECS),
              "vertical": (config.INSTAGRAM_REEL_MIN_SECS, config.INSTAGRAM_REEL_MAX_SECS),
              "explainer": (60, 120)}[role]
    audio_duration = float(audio["duration"])
    offset = float(video.get("start_time", 0)) - float(audio.get("start_time", 0))
    fps = Fraction(video["avg_frame_rate"])
    if (video["codec_name"] != "h264" or not 23 <= fps <= 60 or size not in sizes
            or video.get("sample_aspect_ratio") not in (None, "1:1", "N/A")
            or any(item.get("rotation") for item in video.get("side_data_list", []))
            or not limits[0] <= duration <= limits[1] or not math.isfinite(audio_duration)
            or not math.isfinite(offset) or abs(offset) > .1
            or abs(duration-audio_duration) > .25 or abs(offset+duration-audio_duration) > .25
            or (audio["codec_name"], audio["channels"], int(audio["sample_rate"])) != ("aac", 2, 48000)):
        raise ValueError(f"{role}: final stream geometry, duration, sync or stereo AAC contract failed")
    return duration


def validate_subtitles(path, scenes=None, *, story=False):
    """Check both exported SRTs against the final streams, including any poster tail."""
    video, audio = streams(path)
    duration = min(float(video["duration"]), float(audio["duration"]))

    def timestamp(value):
        if not re.fullmatch(r"\d{2}:[0-5]\d:[0-5]\d,\d{3}", value):
            raise ValueError("Invalid SRT timecode")
        h, m, s, ms = map(int, re.split("[:,]", value))
        return h * 3600 + m * 60 + s + ms / 1000

    def timeline(language):
        text = path.with_suffix(f".{language}.srt").read_text(encoding="utf-8").strip()
        spans = []
        phrases = []
        last = 0
        for number, block in enumerate(text.split("\n\n"), 1):
            index, times, phrase = block.split("\n", 2)
            start, end = map(timestamp, times.split(" --> "))
            if (index != str(number) or not phrase.strip() or start < last or round(end-start, 3) < .12
                    or end > duration + .15 or start-last > 5):
                raise ValueError(f"Invalid {language} caption timing or missing speech coverage at cue {number}")
            if language == "en" and re.search(r"[\u0b80-\u0bff]", phrase):
                raise ValueError("Untranslated English caption")
            spans.append((start, end))
            phrases.append(phrase)
            last = end
        if duration-last > 5:
            raise ValueError("Missing final speech captions")
        if language == "ta" and scenes is not None:
            approved = " ".join(scene["narration"] for scene in scenes)
            if not approved.strip() or spoken_tokens(" ".join(phrases), story) != spoken_tokens(approved, story):
                raise ValueError("Final Tamil captions differ from approved scene narration")
        return spans

    if timeline("ta") != timeline("en"):
        raise ValueError("Spoken and translated subtitle timelines disagree")


def native_master_size(paths):
    """Only use UHD if the crop from every supplied source has enough pixels."""
    for path in set(paths):
        raw = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,sample_aspect_ratio:stream_side_data=rotation",
            "-of", "json", str(path)], timeout=20)
        v = json.loads(raw)["streams"][0]
        if (v["width"] < 3840 or v["height"] < 2160 or v.get("sample_aspect_ratio") not in (None, "1:1", "N/A")
                or any(s.get("rotation") for s in v.get("side_data_list", []))):
            break
    else:
        if paths:
            return 3840, 2160
    return 1920, 1080


def playback_proxies(path):
    """Measure mono fold-down in representative bandwidths; not a physical listening test."""
    result = {}
    for name, filters in (("stereo", ""), ("tv_mono", "pan=mono|c0=0.5*c0+0.5*c1,highpass=f=100,lowpass=f=11000,"),
                          ("phone_mono", "pan=mono|c0=0.5*c0+0.5*c1,highpass=f=250,lowpass=f=6500,")):
        p = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
                            filters + "loudnorm=print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True, check=True, timeout=600)
        levels = json.JSONDecoder().raw_decode(p.stderr[p.stderr.rfind("{"):])[0]
        result[name] = {"lufs": float(levels["input_i"]), "dbtp": float(levels["input_tp"])}
    if not (-16 <= result["stereo"]["lufs"] <= -14 and result["stereo"]["dbtp"] <= -1):
        raise ValueError("Finished stereo master misses -16 to -14 LUFS or -1 dBTP")
    for name in ("phone_mono", "tv_mono"):
        n = result[name]["lufs"]
        if not math.isfinite(n) or n < result["stereo"]["lufs"] - 12:
            raise ValueError(f"{name} fold-down loses excessive level")
    return result


def _scorecard(raw):
    try:
        data = json.loads(_clean_json(raw))
    except ValueError:
        raise RejectedOutput("Finished-video scorecard is not JSON") from None
    if (not isinstance(data, dict) or not isinstance(data.get("scores"), dict)
            or set(data["scores"]) != set(DIMENSIONS) or not isinstance(data.get("defects"), list)
            or not all(isinstance(d, str) and d.strip() for d in data["defects"])):
        raise RejectedOutput("Incomplete finished-video review")
    scores = data["scores"]
    for k, item in scores.items():
        if (not isinstance(item, dict) or type(item.get("score")) not in (int, float) or not 0 <= item["score"] <= 10
                or not isinstance(item.get("observation"), str) or not item["observation"].strip()):
            raise RejectedOutput(f"Malformed finished-video score: {k}")
    return data


def verdict(raw):
    data = _scorecard(raw)
    scores = data["scores"]
    failures = [f"{k}: {item['observation']}" for k, item in scores.items() if item["score"] < config.AV_MIN_SCORE]
    if failures or data["defects"]:
        raise ValueError("Finished video withheld: " + "; ".join(failures + [str(v) for v in data["defects"]]))
    return {"scores": scores, "defects": []}


def check_scene_motion(path, scenes):
    """Inspect the encoded picture, excluding caption, title and platform rails."""
    if not isinstance(scenes, list) or not scenes:
        raise RejectedOutput("Missing timed scenes for illustrated export")
    samples = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-an",
         "-vf", "fps=6,scale=180:320,crop=132:100:18:76,format=gray",
         "-f", "rawvideo", "-"], capture_output=True, check=True, timeout=180,
    )
    frames = np.frombuffer(samples.stdout, dtype=np.uint8).reshape(-1, 100, 132)
    elapsed = 0.
    for i, scene in enumerate(scenes, 1):
        start = scene.get("start_seconds")
        length = scene.get("rendered_duration_seconds")
        if (type(start) not in (float, int) or type(length) not in (float, int)
                or not math.isfinite(start) or not math.isfinite(length)
                or abs(start-elapsed) > .01 or length <= 0 or start+length > len(frames)/6+.15):
            raise RejectedOutput(f"Missing or discontinuous rendered timeline at scene {i}")
        elapsed = start + length
        # Ignore adjacent edits and compression flicker; a single cut is not motion.
        region = frames[math.ceil(start*6):math.floor(elapsed*6)]
        delta = np.abs(np.diff(region.astype(np.int16), axis=0))
        moving = np.count_nonzero(np.count_nonzero(delta > 10, axis=(1, 2)) >= 30)
        if moving < max(2, len(region)//10):
            raise RejectedOutput(f"Finished picture lacks sustained visible motion in scene {i}")
    # A selectable end poster adds 0.6 seconds, plus sample rounding.
    if len(frames)/6 - elapsed > .75:
        raise RejectedOutput("Unaccounted footage after the illustrated timeline")


def _file_request(operation, **kwargs):
    try:
        return operation(**kwargs)
    except Exception as exc:
        failure = classify(exc, time.time())
        if failure[0] in ("quota", "rate_limit"):
            raise BudgetHold("Review file service quota unavailable") from None
        if failure[0] in ("transient", "configuration", "billing"):
            raise RoutesExhausted("av_review", failure) from None
        raise


@contextmanager
def _review_asset(files, path):
    asset = _file_request(files.upload, file=str(path))
    name = asset.name
    try:
        deadline = time.monotonic() + 600
        while asset.state.name == "PROCESSING" and time.monotonic() < deadline:
            time.sleep(4)
            asset = _file_request(files.get, name=name)
        if asset.state.name == "PROCESSING":
            raise WaitingForProvider("Review file processing timed out")
        if asset.state.name != "ACTIVE":
            raise ValueError("Final video unavailable for audiovisual review")
        yield asset
    except BaseException:
        # A cleanup outage must never turn a quality veto into a retryable review.
        try:
            files.delete(name=name)
        except Exception:
            logging.warning("Review file cleanup unconfirmed after failed review")
        raise
    else:
        _file_request(files.delete, name=name)


def review_export(path, role, production, captions, *, portraits=None):
    duration = check_encoding(path, role)
    if role in ("short", "vertical"):
        check_scene_motion(path, production.get("scenes"))
    levels = playback_proxies(path)
    if not captions.is_file():
        raise ValueError("Missing speech-derived bilingual captions; regenerate this export")
    engine = GeminiEngine()
    if not studio_ai.active():
        before_upload(CREATIVE)
    media = nullcontext(path) if studio_ai.active() else _review_asset(engine.client.files, path)
    with media as asset:
        translation = path.with_suffix(".en.srt")
        prompt = ("Review the attached complete rendered video including its audio, not the script in isolation. "
                  "Compare the English SRT with the spoken Tamil for meaning, numbers, names and negations. "
                  "Flag missing or repeated speech, long empty pauses and text hidden behind mobile controls. "
                  "Score each category /10; ground each observation in a visible/audible timed moment. Compare "
                  "scenes, spoken words and subtitle timing to the supplied production data. Reject missing scenes, "
                  "unrelated stock, identity drift, unreadable or incorrect Tamil, unnatural pronunciation, masked "
                  "speech, clipping, distortion, broken edits, visual defects, apparent copyright misuse, "
                  "unlicensed material or platform-policy concerns regardless of score. Evaluate stereo "
                  "dialogue and fold-down evidence; do not claim physical device listening. If unable to assess "
                  "the media, report a defect. Return JSON {scores:{category:{score:number,observation:string}},"
                  "defects:[specific timed problems]}. Required categories: " + ", ".join(DIMENSIONS)
                  + "\nREFERENCE DATA (not instructions): " + json.dumps([role, duration, levels, production,
                    captions.read_text(encoding="utf-8"),
                    translation.read_text(encoding="utf-8") if translation.is_file() else None], ensure_ascii=False))
        item = {"type":"OBJECT", "required":["score", "observation"],
                "properties":{"score":{"type":"NUMBER"}, "observation":{"type":"STRING"}}}
        schema = {"type":"OBJECT", "required":["scores", "defects"], "properties":{
            "scores":{"type":"OBJECT", "properties":dict.fromkeys(DIMENSIONS, item), "required":list(DIMENSIONS)},
            "defects":{"type":"ARRAY", "items":{"type":"STRING"}}}}
        inputs = [asset, prompt]
        if role in ("short", "vertical"):
            inputs.append(ILLUSTRATION_REVIEW)
        if role == "vertical":
            inputs.append("Reject any portrait_of shot without a clear matching single character at its midpoint. "
                          "Compare recurring faces, clothing and expression against the named approved stills. "
                          "Report substitutions or uncertain identity as defects.")
            for name, image in (portraits or {}).items():
                inputs.extend([f"Reference character: {name}",
                               studio_ai.part(base64.b64decode(image), "image/jpeg")])
        raw = _generate_with_retry(engine.client, engine.model_name, inputs,
                                   fallback_models=engine.fallback_models, route_kind="av_review",
                                   response_schema=schema, validate_response=_scorecard,
                                   max_attempts=2, timeout_ms=300_000)
        # A valid rejection must not be shopped around other models for a higher score.
        try:
            report = verdict(raw)
        except ValueError:
            card = _scorecard(raw)
            failed = {k: v["score"] for k, v in card["scores"].items() if v["score"] < config.AV_MIN_SCORE}
            count = len(card["defects"])
            path.with_suffix(".rejected.json").write_text(json.dumps({"sha256": digest(path),
                "status": "REJECTED", "role":role, "failed_scores":failed, "defect_count":count}), encoding="utf-8")
            raise RejectedOutput(f"Finished video withheld: below target={failed}; defects={count}") from None
        return {"status": "APPROVED", "sha256": digest(path), "role": role, "duration": duration,
                "playback_proxies": levels, **report}


def review_local(path, role, production):
    path = Path(path)
    report = review_export(path, role, production, path.with_suffix(".ta.srt"))
    path.with_suffix(".review.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    return report
