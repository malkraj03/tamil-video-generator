"""
Unified daily automation runner.

Runs both pipelines in one application entrypoint:
1. YouTube long-form documentary video (+ optional YouTube Short)
2. Instagram serialized reel episode (one part per day)

This is intended to be called by GitHub Actions or manually:
    python automation_runner.py
"""

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

import pilot_motion
import pilot_handoff
import campaign
import first_season
import studio_ai
import content_strategy as strategy
from production_budget import CREATIVE, VOICE
from daily_cycle import enabled_formats
from generate_once import run_pipeline
from editorial_review import review_vertical
from audience_quality import CandidateRejected
from instagram_reel_engine import render_instagram_reel, ReelDurationError
from instagram_story_engine import InstagramStoryEngine, _check_directed_episode, _check_episode
from instagram_uploader import InstagramUploader
from natural_speech import staging_voice
from release_diagnostics import record
from resilience import RejectedOutput, WaitingForProvider

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("automation")


def _story_script(engine, state):
    try:
        source = first_season.staging_pilot(state) if campaign.active() else None
    except ValueError as exc:
        raise RejectedOutput(str(exc)) from exc
    if source is None:
        return campaign.stage("script", state, lambda: engine.expand_next_part(state), model=CREATIVE)

    # The restored cursor may contain a draft from a different revision. Only
    # this campaign's script checkpoint can resume the repository-owned pilot.
    draft = dict(state)
    pending = draft.pop("pending_episode", None)
    # staging_pilot rejects a published cursor. Never recast a continuing season.
    draft["casting"] = dict(draft.get("casting", {"model": VOICE}), voice=staging_voice("story"))
    episode = campaign.stage("script", [draft, campaign.digest(source)],
                             lambda: engine.expand_next_part(draft), model=CREATIVE)
    if (episode.get("series_id") != state["series_id"] or episode.get("part_number") != 1
            or [s["narration"] for s in episode["scenes"]] != [s["narration"] for s in source["scenes"]]):
        raise RejectedOutput("Staging pilot script differs from checked-out source")
    record("PILOT_SOURCE", source_id=campaign.digest(source)[:16], ignored_pending=bool(pending))
    return episode


def run_instagram_pipeline(skip_upload: bool = False, *, draft_file=None, studio_journal=None) -> dict:
    result = {
        "success": False,
        "series_id": None,
        "part_number": None,
        "reel_path": None,
        "media_id": None,
        "state_advanced": False,
        "error": None,
    }
    stage = "episode preparation"
    try:
        engine = InstagramStoryEngine()
        if draft_file:
            engine.state_file = draft_file
        if studio_journal is not None:
            active = engine.load_state()
            if active and not engine.remaining_parts(active):
                active = None
            ideas = strategy.discover("vertical", studio_journal, active)
            engine.direction = ideas[0]
            engine.studio_journal = studio_journal
        existing_series = (campaign.stage("existing_series", studio_journal["cycle"]["cycle_id"],
                                          lambda: bool(active)) if studio_journal is not None else False)
        state = campaign.stage("story_bible", {}, engine.ensure_active_series, model=CREATIVE)
        episode = _story_script(engine, state)
        if campaign.active():
            state["casting"] = episode["casting"]
        if not (episode.get("series_tamil_title") or episode.get("series_title")):
            raise ValueError("Pending episode needs a series title before SEO")
        if not episode.get("continuity_state"):
            raise ValueError("Pending episode needs a continuity handoff before production")
        directions = pilot_handoff.reviewed_directions() if campaign.active() else None
        if directions:
            if not pilot_motion.matches(episode) or first_season.staging_pilot(state) is None:
                raise RejectedOutput("Reviewed directions do not belong to this pilot")
            record("REVIEWED_PILOT_DIRECTIONS", direction_id=campaign.digest(directions)[:16])

        def review(candidate):
            if not studio_ai.active():
                candidate = pilot_motion.direct(candidate, directions)
            validate = _check_directed_episode if candidate.get("continuity_state") else _check_episode
            def check(s):
                validate(json.dumps(s), candidate["part_number"])
                if studio_journal is not None:
                    strategy.check_episode(s, state)
                    strategy.check_copy(s, studio_journal, engine.direction)

            approved = review_vertical(engine, candidate, {"series_bible": state.get("series_bible"),
                "finale": candidate["part_number"] == len(state["parts"]),
                "previous": state.get("continuity_state"), "outline": candidate.get("outline"),
                "season_number": state.get("season_number", 1),
                "handoff": candidate.get("continuity_state"), "direction": getattr(engine, "direction", None),
                "recent": strategy.recent(studio_journal) if studio_journal is not None else []},
                check, factual=False)
            if pilot_motion.matches(candidate) and not pilot_motion.matches(approved):
                raise ValueError("Revised pilot no longer matches directed motion; review the shot plan")
            approved["finale"] = candidate["part_number"] == len(state["parts"])
            if studio_journal is not None:
                approved["creative_direction"] = engine.direction
                approved["theme"] = state["theme"]
                approved["category"] = state["theme"]
            state["pending_episode"] = approved
            engine.save_state(state)
            return approved
        stage = "episode editorial review"
        review_inputs = [episode, directions] if directions else episode
        try:
            episode = campaign.stage("editorial", review_inputs, lambda: review(episode), model=CREATIVE)
        except CandidateRejected:
            if studio_journal is None or len(ideas) < 2:
                raise
            # Retry one alternate staging, never skip a published episode or reset its cast.
            engine.direction = ideas[1]
            if existing_series:
                state = dict(state)
                state.pop("pending_episode", None)
            else:
                def replacement():
                    engine.prior_hooks = state.get("season_history", [])
                    outline = engine.generate_series_outline()
                    if outline["one_line_hook"].casefold() in {h.casefold() for h in engine.prior_hooks}:
                        raise CandidateRejected("Repeated replacement series")
                    return dict(outline, season_history=engine.prior_hooks, season_number=state["season_number"])
                state = campaign.stage("replacement_bible", engine.direction, replacement, model=CREATIVE)
            episode = campaign.stage("replacement_episode", [state, engine.direction],
                                     lambda: engine.expand_next_part(state), model=CREATIVE)
            episode = campaign.stage("editorial", [engine.direction, episode], lambda: review(episode), model=CREATIVE)
        if studio_journal is not None:
            strategy.check_episode(episode, state)
            strategy.check_copy(episode, studio_journal, engine.direction)
            episode["FINAL_APPROVED_SCENE_PLAN"] = episode["scenes"]
        if campaign.active() or studio_ai.active():
            state["pending_episode"] = episode
            state["casting"] = episode["casting"]
            engine.save_state(state)
        run_id = ("ig_" + campaign.digest(studio_journal["cycle"]["cycle_id"])[:20] if studio_journal is not None
                  else datetime.now().strftime("ig_%Y%m%d_%H%M%S"))
        try:
            stage = "narration, captions or rendering"
            reel_path = render_instagram_reel(episode, run_id)
        except ReelDurationError as exc:
            logger.info("Revising episode once using measured narration duration")
            duration = exc.duration
            episode = campaign.stage("revised_editorial", [episode, duration],
                lambda: review(engine.revise_episode_duration(episode, duration)), model=CREATIVE)
            if studio_journal is not None:
                episode["FINAL_APPROVED_SCENE_PLAN"] = episode["scenes"]
            if campaign.active() or studio_ai.active():
                state["pending_episode"] = episode
                engine.save_state(state)
            reel_path = render_instagram_reel(episode, run_id + "_revised")
        if not reel_path:
            result["failure_stage"] = stage
            result["error"] = "Instagram reel render failed"
            return result

        result["series_id"] = state.get("series_id")
        result["part_number"] = episode.get("part_number")
        result["reel_path"] = str(reel_path)
        # Preserve the exact episode/caption that belongs to this render.
        manifest_path = reel_path.with_suffix(".json")
        manifest_path.write_text(json.dumps({
            "episode": episode, "reel_path": str(reel_path),
            "series_id": state["series_id"], "part_number": episode["part_number"],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        result["manifest_path"] = str(manifest_path)

        media_id = None
        state_advanced = False
        if not skip_upload:
            stage = "publication"
            uploader = InstagramUploader()
            if uploader.enabled:
                from seo_package import local_package
                package = local_package(reel_path, "vertical", episode)
                media_id = uploader.upload_reel(str(reel_path), package["caption"])
                if not media_id:
                    result["error"] = "Instagram upload failed"
                    return result
                engine.mark_part_complete(state, episode, str(reel_path), media_id)
                state_advanced = True
            else:
                raise RuntimeError("Instagram uploader not configured; part not consumed")
        else:
            logger.info("Instagram upload skipped; keeping current part unconsumed")
        result["media_id"] = media_id
        result["state_advanced"] = state_advanced
        result["success"] = True
        return result
    except WaitingForProvider:
        logger.warning("Instagram waiting at %s", stage)
        raise
    except RejectedOutput as exc:
        logger.warning("Instagram withheld at %s: %s", stage, exc)
        result.update(failure_stage=stage, error=str(exc), rejected=True)
        return result
    except Exception as e:
        result["failure_stage"] = stage
        logger.error("Instagram pipeline failed at %s (%s)", stage, type(e).__name__)
        result["error"] = str(e)
        return result


def run_daily(skip_youtube: bool = False, skip_youtube_upload: bool = False,
              skip_instagram: bool = False, skip_instagram_upload: bool = False,
              resolution: str = "1920x1080", fps: int = 30) -> dict:
    summary = {
        "success": True,
        "youtube": None,
        "instagram": None,
    }

    if not skip_youtube and "youtube" in enabled_formats():
        logger.info("Running YouTube pipeline...")
        yt = run_pipeline(
            skip_upload=skip_youtube_upload,
            resolution=resolution,
            fps=fps,
        )
        summary["youtube"] = yt
        if not yt.get("success"):
            summary["success"] = False

    if not skip_instagram and "instagram" in enabled_formats():
        logger.info("Running Instagram pipeline...")
        ig = run_instagram_pipeline(skip_upload=skip_instagram_upload)
        summary["instagram"] = ig
        if not ig.get("success"):
            summary["success"] = False

    return summary


def main():
    parser = argparse.ArgumentParser(description="Run daily YouTube + Instagram automation")
    parser.add_argument("--skip-youtube", action="store_true")
    parser.add_argument("--skip-youtube-upload", action="store_true")
    parser.add_argument("--skip-instagram", action="store_true")
    parser.add_argument("--skip-instagram-upload", action="store_true")
    parser.add_argument("--resolution", default="1920x1080")
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args()

    for d in ["audio_output", "videos", "images", "stock_videos", "thumbnails", "temp", "state"]:
        Path(d).mkdir(exist_ok=True)

    summary = run_daily(
        skip_youtube=args.skip_youtube,
        skip_youtube_upload=args.skip_youtube_upload,
        skip_instagram=args.skip_instagram,
        skip_instagram_upload=args.skip_instagram_upload,
        resolution=args.resolution,
        fps=args.fps,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    sys.exit(0 if summary["success"] else 1)


if __name__ == "__main__":
    main()
