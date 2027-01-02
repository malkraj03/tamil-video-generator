"""
Generate Once - full pipeline: topic -> research -> script -> screenplay ->
TTS -> visuals -> video -> thumbnail -> QC -> YouTube upload.

Designed for CI/CD (GitHub Actions). Runs once, produces one video.

Usage:
    python generate_once.py
    python generate_once.py --skip-upload     # skip YouTube
    python generate_once.py --resolution 1280x720 --fps 24
"""

import argparse
import hashlib
import json
import logging
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

import campaign
import cinematic
import studio_ai
from audience_quality import CandidateRejected
from daily_cycle import enabled_formats
from resilience import WaitingForProvider
from visual_engine import footage_manifest

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("pipeline")


def _verified_review(topic, draft, receipt):
    from audience_quality import require_report
    from editorial_review import fingerprint, verify_facts

    if receipt.get("status") != "APPROVED":
        return False
    try:
        require_report(receipt, draft["scenes"], True)
    except ValueError:
        return False
    citations = receipt.get("scene_citations")
    if not citations or receipt.get("digest") != fingerprint([topic, draft, citations]):
        return False
    verify_facts(draft["scenes"], topic["evidence"], citations)
    return True


def _editorial_plan(gemini, checkpoint=None):
    from screenplay_engine import build_screenplay, verify_narration
    from editorial_review import approve, request
    from gemini_engine import DOCUMENTARY_BRIEF, _script_issues
    from resilience import Manager, RejectedOutput, RoutesExhausted

    def staged(name, key, make):
        return campaign.stage("documentary_"+name, key, make) if studio_ai.active() else make()

    if checkpoint and checkpoint.is_file():
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        topic, script = saved["topic"], saved["script"]
        if saved.get("review", {}).get("status") == "APPROVED":
            draft = {k: saved[k] for k in ("script", "scenes", "queries", "metadata")}
            if _verified_review(topic, draft, saved["review"]):
                verify_narration(script, draft["scenes"], documentary=True)
                return saved
        if not topic.get("evidence"):
            topic = gemini.research_topic(topic)
    else:
        lead = staged("lead", "initial", gemini.generate_topic)
        try:
            topic = staged("research", lead, lambda: gemini.research_topic(lead))
        except (RejectedOutput, RoutesExhausted) as exc:
            if isinstance(exc, RoutesExhausted) and (exc.stage != "research" or lead.get("category") != "Trending Topics"):
                raise
            Manager().guard("automatic_fallback")
            logger.warning("Research could not support the first documentary lead; trying one different evergreen topic")
            lead = staged("lead", "evergreen", lambda: gemini.generate_topic(category="Engineering Marvels"))
            topic = staged("research", lead, lambda: gemini.research_topic(lead))
        script = staged("script", [topic, DOCUMENTARY_BRIEF], lambda: gemini.generate_script(topic))
    def produce(text):
        scenes = [{**s, "sentences": s["sentences"][i:i+2], "narration": " ".join(s["sentences"][i:i+2])}
                  for s in build_screenplay(text) for i in range(0, len(s["sentences"]), 2)]
        verify_narration(text, scenes, documentary=True)
        queries = gemini.generate_scene_queries(scenes)
        if len(queries) != len(scenes):
            raise ValueError("Visual queries must match every shot")
        return dict(script=text, scenes=scenes, queries=queries, metadata=gemini.generate_metadata(topic, text))
    def revise(old, issues):
        text = request(gemini, "Rewrite the complete documentary narration, preserving its [SECTION: ...] markers. "
                       f"{DOCUMENTARY_BRIEF} Address the editor's issues using only supplied evidence. No commentary.\n"
                       + json.dumps([topic, old["script"], issues], ensure_ascii=False))
        if _script_issues(text):
            raise ValueError("Documentary rewrite did not meet the script contract")
        return produce(text)
    def assess():
        initial = staged("plan", [topic, script], lambda: produce(script))
        return approve(gemini, "documentary", initial, topic, revise, factual=True)
    try:
        draft, review = assess()
    except CandidateRejected:
        if not studio_ai.active():
            raise
        lead = staged("lead", "replacement", gemini.generate_topic)
        if lead["topic"].strip().casefold() == topic["topic"].strip().casefold():
            raise CandidateRejected("Repeated documentary lead")
        topic = staged("research", lead, lambda: gemini.research_topic(lead))
        script = staged("script", topic, lambda: gemini.generate_script(topic))
        draft, review = assess()
    plan = dict(topic=topic, **draft, review=review)
    if checkpoint:
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        tmp = checkpoint.with_suffix(".tmp")
        tmp.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        tmp.replace(checkpoint)
    return plan


def _prepare_content(gemini, run_id, w, h, checkpoint=None):
    import config
    from visual_engine import fetch_scene_videos, require_motion_coverage
    from moviepy.editor import VideoFileClip

    plan = _editorial_plan(gemini, checkpoint)
    scenes, queries = plan["scenes"], plan["queries"]
    topic = {**plan["topic"], "approved_metadata": plan["metadata"], "editorial_review": plan["review"]}
    if studio_ai.active():
        # Wait for verified narration to set the exact duration of every 3D shot.
        return topic, plan["script"], scenes, [], []
    videos = fetch_scene_videos(queries, width=w, height=h, distinct=True) if config.USE_STOCK_VIDEO else []
    require_motion_coverage(videos, len(scenes))
    images = []
    for i, source in enumerate(videos):
        image = config.IMAGE_DIR / f"{run_id}_shot_{i:03d}.jpg"
        with VideoFileClip(str(source), audio=False) as clip:
            clip.save_frame(str(image), t=min(1, clip.duration / 2))
        images.append(image)
    return topic, plan["script"], scenes, images, videos


def _load_draft(path):
    import re
    from visual_engine import require_motion_coverage
    draft = json.loads(Path(path).read_text(encoding="utf-8"))
    run_id = draft.get("run_id", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError("Invalid draft run ID")
    scenes = draft["scenes"]
    if not scenes or not draft["script"].strip() or not draft["topic"].get("topic"):
        raise ValueError("Incomplete draft content")
    if any(not scene.get("sentences") for scene in scenes):
        raise ValueError("Draft has an empty shot")
    images = [Path(p) for p in draft["scene_images"]]
    videos = [Path(p) for p in draft["scene_videos"]]
    if studio_ai.active() and not images and not videos:
        return run_id, draft["topic"], draft["script"], scenes, images, videos
    if len(images) != len(scenes) or len(videos) != len(scenes):
        raise ValueError("Draft footage does not match its shots")
    if any(not p.is_file() for p in images):
        raise ValueError("Draft thumbnail sources are missing")
    require_motion_coverage(videos, len(scenes))
    return run_id, draft["topic"], draft["script"], scenes, images, videos


def run_pipeline(skip_upload: bool = False, resolution: str = "1920x1080",
                 fps: int = 30, resume_draft: str = None, editorial_checkpoint=None, make_excerpt=True) -> dict:
    """Execute the complete video-generation pipeline."""

    result = {
        "success": False, "video_path": None, "video_id": None,
        "title": None, "error": None,
    }
    if "youtube" not in enabled_formats():
        return {**result, "failure_stage": "configuration", "error": "PAUSED_BY_FEATURE_FLAG"}
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    stage = "configuration or motion sources"

    try:
        # ── override resolution/fps if requested ─────────────
        import config
        w, h = map(int, resolution.split("x"))
        config.VIDEO_WIDTH = w
        config.VIDEO_HEIGHT = h
        config.VIDEO_FPS = fps
        from visual_engine import require_motion_source
        if not studio_ai.active():
            require_motion_source()

        from gemini_engine import GeminiEngine
        gemini = GeminiEngine()
        stage = "topic, script or motion footage"
        work = config.TEMP_DIR / "cycle-work" if os.getenv("DOCUMENTARY_TRANCHE") == "true" else None
        if work and (work / "draft.json").exists():
            resume_draft = work / "draft.json"
            saved = json.loads(resume_draft.read_text())
            for asset in set(saved["scene_images"] + saved["scene_videos"]):
                path = Path(asset)
                if path.parent != work:
                    raise ValueError("Restored documentary asset outside slot checkpoint")
                with path.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != path.stem:
                        raise ValueError("Restored documentary asset hash mismatch")
        if resume_draft:
            run_id, topic_data, script, scenes, scene_images, scene_videos = _load_draft(resume_draft)
            context = {k: v for k, v in topic_data.items() if k not in ("approved_metadata", "editorial_review")}
            restored = dict(script=script, scenes=scenes, metadata=topic_data.get("approved_metadata"),
                            queries=[s.get("direction", {}).get("visual_query") for s in scenes])
            receipt = topic_data.get("editorial_review", {})
            if not _verified_review(context, restored, receipt):
                raise ValueError("Draft lacks a matching editorial approval; generate a reviewed plan instead")
            logger.info("Resuming saved draft %s (%s shots)", run_id, len(scenes))
        else:
            topic_data, script, scenes, scene_images, scene_videos = _prepare_content(
                gemini, run_id, w, h, editorial_checkpoint)

        blocking = cinematic.plan(scenes, portrait=False, explainer=True) if studio_ai.active() else None
        if work and resume_draft:
            footage = saved.get("footage", [])
            if (len(footage) != len(scene_videos) or len(set(scene_videos)) != len(scene_videos)
                    or any(record.get("sha256") != video.stem or not record.get("source") or not record.get("license")
                           for video, record in zip(scene_videos, footage))):
                raise ValueError("Restored documentary needs matching footage provenance")
        else:
            footage = footage_manifest(scene_videos)
        from tts_engine import TTSEngine
        from dataclasses import asdict
        locked = json.loads((work/"identity.json").read_text()) if work and (work/"identity.json").is_file() else None
        voice = locked[2] if locked else None
        if studio_ai.active():
            voice = studio_ai.explainer_voice()
        tts = TTSEngine(category=topic_data.get("category", ""), topic=topic_data["topic"],
                        expressive_voice=voice)
        if work:
            work.mkdir(exist_ok=True)
            identity = [os.environ["PRODUCTION_CYCLE_ID"], tts._narrator.model, tts.narration_profile.voice]
            identity_path = work / "identity.json"
            if identity_path.exists() and json.loads(identity_path.read_text()) != identity:
                raise ValueError("Documentary checkpoint cycle, voice or model mismatch")
            identity_path.write_text(json.dumps(identity))
            if not resume_draft:
                def keep(source):
                    source = Path(source)
                    with source.open("rb") as stream:
                        digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    target = work / (digest + source.suffix)
                    if not target.exists():
                        shutil.copyfile(source, target)
                    return target
                scene_images = [keep(p) for p in scene_images]
                scene_videos = [keep(p) if p else p for p in scene_videos]
        # Keep an editorial checkpoint if a provider fails later in the run.
        (config.TEMP_DIR / f"{run_id}_draft.json").write_text(json.dumps({
            "run_id": run_id, "topic": topic_data, "script": script, "footage": footage,
            "scenes": scenes, "scene_images": [str(p) for p in scene_images],
            "scene_videos": [str(p) for p in scene_videos],
            "narration_profile": (asdict(tts.narration_profile)
                                  if tts.narration_profile else None),
            "speech_model": tts._narrator.model if tts._narrator else None,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        if work and not resume_draft:
            shutil.copyfile(config.TEMP_DIR / f"{run_id}_draft.json", work / "draft.json")
        # ── STEP 6: TTS ──────────────────────────────────────
        logger.info("=" * 60)
        logger.info("STEP 6: Generating Tamil narration audio...")
        logger.info("=" * 60)

        stage = "narration"
        sentence_audios = tts.generate_scene_audio(scenes, run_id)
        from caption_engine import transcribe_voice, write_srt
        stage = "recorded speech alignment"
        transcribe_voice(sentence_audios, gemini, cache_dir=config.TEMP_DIR / "caption_cache", repair=tts.repair_chapter)
        combined_audio = tts.combine_audio(sentence_audios, run_id)
        elapsed, chapters = 0.0, []
        for audio in sentence_audios:
            for idx, seconds in audio.visual_shots:
                scene = scenes[idx]
                if not chapters or chapters[-1]["section"] != scene["section"]:
                    chapters.append(dict(section=scene["section"], start_seconds=int(elapsed)))
                scene.update(start_seconds=round(elapsed, 3), duration_seconds=round(seconds, 3))
                elapsed += seconds
        duration = sum(sa.clip_duration_s for sa in sentence_audios) + config.LONG_OUTRO_SECONDS
        stage = "narration duration"
        if not config.VIDEO_MIN_DURATION_SECS <= duration <= config.VIDEO_MAX_DURATION_SECS:
            if editorial_checkpoint:
                editorial_checkpoint.unlink(missing_ok=True)
            raise ValueError(f"Finished narration would produce {duration:.1f}s; revise script to "
                             f"{config.VIDEO_MIN_DURATION_SECS}-{config.VIDEO_MAX_DURATION_SECS}s")
        write_srt(sentence_audios, config.VIDEO_DIR / f"tamil_video_{run_id}.ta.srt")
        write_srt(sentence_audios, config.VIDEO_DIR / f"tamil_video_{run_id}.en.srt")
        total_audio_dur = sum(sa.duration_s for sa in sentence_audios)
        logger.info(f"Total narration: {total_audio_dur:.1f}s ({total_audio_dur/60:.1f} min)")

        # ── STEP 7: Video composition ────────────────────────
        logger.info("=" * 60)
        logger.info("STEP 7: Composing video...")
        logger.info("=" * 60)

        if blocking:
            from visual_engine import require_motion_coverage
            from moviepy.editor import VideoFileClip
            stage = "cinematic 3D footage"
            scene_videos = cinematic.render(blocking, sentence_audios, portrait=False)
            require_motion_coverage(scene_videos, len(scenes))
            footage = footage_manifest(scene_videos)
            scene_images = []
            for i, source in enumerate(scene_videos):
                image = config.IMAGE_DIR / f"{run_id}_shot_{i:03d}.jpg"
                with VideoFileClip(str(source), audio=False) as clip:
                    clip.save_frame(str(image), t=clip.duration * .45)
                scene_images.append(image)
        from video_engine import VideoEngine
        stage = "video composition"
        video_eng = VideoEngine()
        if (w, h) in ((1920, 1080), (3840, 2160)):
            from render_review import native_master_size
            video_eng.w, video_eng.h = native_master_size(scene_videos)
        video_path = video_eng.compose(
            sentence_audios=sentence_audios,
            scene_images=scene_images,
            scenes=scenes,
            title=topic_data["topic"],
            run_id=run_id,
            scene_videos=scene_videos,
        )
        result["video_path"] = str(video_path)

        # ── STEP 7b: Generate a vertical Short from the opening ──
        logger.info("=" * 60)
        logger.info("STEP 7b: Generating vertical Short...")
        logger.info("=" * 60)

        from config import USE_STOCK_VIDEO
        if USE_STOCK_VIDEO and scene_videos:
            sv = scene_videos
        else:
            sv = []
        try:
            from shorts_engine import generate_short
            short_path = make_excerpt and generate_short(
                sentence_audios=sentence_audios,
                scene_images=scene_images,
                scene_videos=sv,
                title=topic_data["topic"],
                run_id=run_id,
            )
            if short_path:
                result["short_path"] = str(short_path)
                logger.info(f"Short created: {short_path}")
        except Exception as e:
            logger.warning(f"Short generation failed; continuing without short: {e}")

        # ── STEP 8: Metadata ────────────────────────────────
        logger.info("=" * 60)
        logger.info("STEP 8: Generating YouTube metadata...")
        logger.info("=" * 60)

        stage = "metadata and thumbnail"
        metadata = topic_data["approved_metadata"]
        title = metadata["title"]
        description = metadata["description"]
        if topic_data.get("sources"):
            description += "\n\nReferences:\n" + "\n".join(topic_data["sources"])
        description += "\n\nNarrated in Tamil and English with synthetic speech. Visuals are illustrative."
        description += "\n\n" + "\n".join(f"{c['start_seconds']//60}:{c['start_seconds']%60:02d} {c['section']}" for c in chapters)
        tags = metadata.get("tags", [topic_data.get("category", "Tamil Facts"), "Tamil", "facts"])
        result["title"] = title
        logger.info(f"Title: {title}")

        # ── STEP 9: Thumbnail ────────────────────────────────
        logger.info("=" * 60)
        logger.info("STEP 9: Generating thumbnail...")
        logger.info("=" * 60)

        from thumbnail_engine import generate_thumbnail
        thumb_text = metadata.get("thumbnail_text", metadata.get("tamil_title", title))
        try:
            thumb_path = generate_thumbnail(thumb_text, scene_images, run_id)
        except Exception as e:
            logger.warning(f"Thumbnail generation failed; reusing first scene image: {e}")
            thumb_path = Path(scene_images[0])

        # ── STEP 10: Quality Control ─────────────────────────
        logger.info("=" * 60)
        logger.info("STEP 10: Running quality checks...")
        logger.info("=" * 60)

        from quality_control import run_qc
        stage = "release quality checks"
        passed, issues = run_qc(
            video_path=video_path,
            audio_path=combined_audio,
            thumbnail_path=thumb_path,
            title=title,
            description=description,
        )

        if not passed:
            logger.error("QC FAILED — video will NOT be published")
            for issue in issues:
                logger.error(f"  - {issue}")
            result["error"] = f"QC failed: {'; '.join(issues)}"
            result["failure_stage"] = stage
            result["success"] = False
            result["qc_passed"] = False
            return result

        logger.info("QC PASSED")
        # Publish these exact reviewed artifacts later without another generation run.
        manifest = {
            "run_id": run_id, "video_path": str(video_path),
            "audio_path": str(combined_audio), "thumbnail_path": str(thumb_path),
            "short_path": result.get("short_path"), "title": title,
            "description": description, "tags": tags, "qc_passed": True,
            "speech_model": tts._narrator.model if tts._narrator else None,
            "production": {"topic": topic_data, "voiceover": script, "scenes": scenes, "footage": footage,
                           **({"cinematic_shots": blocking, "narrator_slot": tts.narration_profile.voice} if blocking else {}),
                           "thumbnail_text": thumb_text, "FINAL_APPROVED_SCRIPT": script,
                           "FINAL_APPROVED_SCENE_PLAN": scenes, "FINAL_VIDEO_PROMPTS": [s.get("direction") for s in scenes],
                           "FINAL_METADATA": {**metadata, "description": description, "chapters": chapters},
                           **topic_data.get("editorial_review", {})},
        }
        manifest_path = config.TEMP_DIR / f"{run_id}_render.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        result["manifest_path"] = str(manifest_path)

        # ── STEP 11: YouTube Upload ──────────────────────────
        if not skip_upload:
            logger.info("=" * 60)
            logger.info("STEP 11: Uploading to YouTube...")
            logger.info("=" * 60)

            has_creds = all([
                os.getenv("YOUTUBE_CLIENT_ID"),
                os.getenv("YOUTUBE_CLIENT_SECRET"),
                os.getenv("YOUTUBE_REFRESH_TOKEN"),
            ]) or os.path.exists("credentials.json")

            if has_creds:
                from seo_package import local_package, upload_fields
                fields = upload_fields("long", local_package(video_path, "long", manifest["production"]))
                from youtube_uploader import YouTubeUploader
                uploader = YouTubeUploader()
                if uploader.youtube:
                    video_id = uploader.upload_video(
                        video_path=str(video_path),
                        **fields,
                        privacy_status="public",
                    )
                    if video_id:
                        result["video_id"] = video_id
                        logger.info(f"Uploaded! https://www.youtube.com/watch?v={video_id}")

                        # Set thumbnail
                        uploader.set_thumbnail(video_id, str(thumb_path))

                        # Upload the Short as a separate vertical video
                        short_path = result.get("short_path")
                        if short_path and os.path.exists(short_path):
                            short_fields = upload_fields("short", local_package(short_path, "short",
                                                       {"topic": topic_data, "format": "standalone excerpt"}))
                            short_id = uploader.upload_video(
                                video_path=short_path,
                                **short_fields,
                                privacy_status="public",
                            )
                            if short_id:
                                result["short_id"] = short_id
                                logger.info(f"Short uploaded! "
                                             f"https://www.youtube.com/shorts/{short_id}")
                            else:
                                result["error"] = "Short upload not confirmed; reconcile before retrying"
                    else:
                        logger.warning("YouTube upload returned no video ID")
                        result["error"] = "Upload failed"
                else:
                    result["error"] = "YouTube auth failed"
            else:
                logger.info("No YouTube credentials found, skipping upload")
                result["error"] = "No credentials"
        else:
            logger.info("STEP 11: Skipped (--skip-upload)")

        # ── STEP 12: Cleanup ─────────────────────────────────
        logger.info("=" * 60)
        logger.info("STEP 12: Cleanup...")
        logger.info("=" * 60)
        tts.cleanup(run_id)
        logger.info("Temporary audio files removed")

        result["success"] = skip_upload or (bool(result.get("video_id")) and not result.get("error"))
        result["qc_passed"] = True
        logger.info("=" * 60)
        logger.info("Pipeline outcome: %s", "completed" if result["success"] else "incomplete")
        logger.info("=" * 60)

    except Exception as e:
        if isinstance(e, WaitingForProvider):
            raise
        logger.error(f"Pipeline failed: {e}", exc_info=True)
        result["error"] = str(e)
        result["failure_stage"] = stage

    return result


def main():
    parser = argparse.ArgumentParser(
        description="Generate a Tamil video and optionally upload to YouTube"
    )
    parser.add_argument("--skip-upload", action="store_true")
    parser.add_argument("--resolution", default="1920x1080")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--resume-draft", help="Resume a saved temp/*_draft.json without regenerating content")
    args = parser.parse_args()

    # Create output directories
    for d in ["audio_output", "videos", "images", "thumbnails", "temp"]:
        Path(d).mkdir(exist_ok=True)

    result = run_pipeline(
        skip_upload=args.skip_upload,
        resolution=args.resolution,
        fps=args.fps,
        resume_draft=args.resume_draft,
    )

    print("\n" + "=" * 60)
    print("RESULT SUMMARY")
    print("=" * 60)
    print(f"Success:    {result['success']}")
    print(f"Title:      {result.get('title', 'N/A')}")
    print(f"Video:      {result.get('video_path', 'N/A')}")
    print(f"YouTube ID: {result.get('video_id', 'N/A')}")
    print(f"Short ID:   {result.get('short_id', 'N/A')}")
    print(f"QC Passed:  {result.get('qc_passed', 'N/A')}")
    if result.get("error"):
        print(f"Error:      {result['error']}")
    print("=" * 60)

    sys.exit(0 if result["success"] else 1)


if __name__ == "__main__":
    main()
