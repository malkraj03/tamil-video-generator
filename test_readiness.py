"""Offline scheduled-worker rehearsal: no provider access or publication."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

import daily_cycle as cycle
import daily_delivery as delivery
import first_season
import pilot_motion
import production_budget as budget
import shorts_engine as vertical
from caption_engine import TranscriptMismatch, transcribe_voice
from seo_performance import creative_hint
from render_review import DIMENSIONS, digest, validate_subtitles
from tts_engine import HookTimingError, SentenceAudio, TTSEngine
from visual_engine import footage_manifest


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("model_routing.STATE_DIR", self.root))
        self.enterContext(patch.dict(os.environ, ENABLE_INSTAGRAM_REELS="true",
            ENABLE_YOUTUBE_SHORTS="true", ENABLE_YOUTUBE_LONG_VIDEO="true",
            PRODUCTION_PHASE="PHASE_1", CONTENT_MODE="SHORT_FORM_ONLY"))

    def test_all_platforms_alternate_across_restart_and_failed_documentary(self):
        journal = {}
        first_film = None
        for day, slot in (("2026-12-29", "A"), ("2026-12-31", "B"),
                          ("2027-01-02", "B"), ("2027-01-04", "A"), ("2027-01-06", "B")):
            journal = json.loads(json.dumps(journal))
            self.assertEqual(cycle.claim(journal, day, day), "new")
            current = journal["cycle"]
            self.assertEqual(current["destinations"], cycle.BUNDLES[slot])
            self.assertEqual(cycle.claim(journal, day, "duplicate"), "done")
            if day == "2026-12-31":
                first_film = current["cycle_id"]
                current["production_status"] = "WAITING_FOR_QUOTA"
                self.assertEqual(cycle.claim(journal, "2027-01-01", "early"), "done")
                continue
            if day == "2027-01-02":
                self.assertEqual(first_film, current["cycle_id"])
            cycle.complete(journal, dict(destinations=current["destinations"],
                receipts={d: {"id": d + day} for d in current["destinations"]}))
        self.assertEqual(journal["cycle"]["cycle_index"], 3)

    def test_preflight_checks_identity_and_footage_without_admission(self):
        obs = dict(project_id="stage-project", environment="staging", source="Google AI Studio",
                   dedicated_project=True, billing="unbilled", no_paid_overages=True,
                   key_sha256=hashlib.sha256(b"fixture").hexdigest(),
                   verified_at=datetime.now(timezone.utc).isoformat(),
                   models={m: dict(free=True, rpm=3, rpd=20, remaining=20, tpm=10000, max_input_tokens=9000)
                           for m in budget.COSTS["youtube"]})
        with patch.dict(os.environ, DRY_RUN="true", GITHUB_ACTIONS="true", FREE_TIER_ONLY="true",
                        COST_MODE="ZERO_BUDGET", GEMINI_API_KEY="fixture", TTS_PROVIDER="gemini",
                        GEMINI_TTS_MODEL=budget.VOICE, GEMINI_PROJECT_ID="stage-project",
                        PRODUCTION_GEMINI_PROJECT_ID="stage-project", ZERO_BUDGET_SNAPSHOT=json.dumps(obs)), \
                patch("instagram_story_engine.InstagramStoryEngine") as engine, \
                patch("visual_engine.require_motion_source") as motion:
            with self.assertRaisesRegex(budget.BudgetHold, "separate"):
                budget.staging_preflight()
            os.environ["PRODUCTION_GEMINI_PROJECT_ID"] = "production-project"
            engine.return_value.load_state.return_value = {}
            with redirect_stdout(StringIO()), patch.dict(os.environ, GITHUB_OUTPUT=str(self.root/"probe")):
                budget.staging_preflight()
            self.assertEqual((self.root/"probe").read_text().strip(), "probe_reel=true")
            motion.assert_called_once()
            engine.return_value.load_state.return_value = dict(first_season.outline(), series_id="third-bell-s1",
                next_part_index=0, pending_episode={"part_number": 1}, published=[])
            with patch.dict(os.environ, STAGING_CAMPAIGN="true", GITHUB_OUTPUT=str(self.root/"pilot-probe")), \
                    redirect_stdout(StringIO()):
                budget.staging_preflight()
            self.assertEqual((self.root/"pilot-probe").read_text().strip(), "probe_reel=true")
            engine.return_value.load_state.return_value = {"pending_episode": {"part_number": 1}, "next_part_index": 0}
            with patch.dict(os.environ, GITHUB_ENV=str(self.root/"env")), redirect_stdout(StringIO()):
                budget.staging_preflight()
            self.assertEqual((self.root/"env").read_text().strip(), "STAGING_HELD_FORMATS=instagram")
            motion.side_effect = ValueError("No footage")
            with self.assertRaisesRegex(ValueError, "footage"):
                budget.staging_preflight()
            self.assertFalse((self.root/"budget-staging.json").exists())

    def test_unstaged_revision_does_not_take_a_live_slot(self):
        now = cycle.scheduled_time("2027-01-15")
        with patch.dict(os.environ, DRY_RUN="false", GITHUB_SHA="unvalidated", GITHUB_RUN_ID="42",
                        GITHUB_OUTPUT=str(self.root/"out"), RUN_CREATED_AT=now.isoformat(),
                        ENABLE_YOUTUBE_LONG_VIDEO="false", AUTOMATION_STATE_GIT=""), \
                patch.object(cycle, "STATE_DIR", self.root), patch.object(sys, "argv", ["cycle","plan"]), \
                patch.object(cycle, "datetime", wraps=datetime) as dt:
            dt.now.return_value = now
            with self.assertRaisesRegex(budget.BudgetHold, "Production blocked"):
                cycle.cli()
            self.assertFalse((self.root/"delivery.json").exists())

    def test_dry_prepare_partial_staging_and_sidecar_integrity(self):
        bundle = self.root/"delivery"
        source = self.root/"source.mp4"
        source.write_bytes(b"isolated motion fixture")
        for lang, text in (("ta", "எப்படி?"), ("en", "How?")):
            source.with_suffix(f".{lang}.srt").write_text(f"1\n00:00:00,200 --> 00:00:01,500\n{text}\n")
        report = dict(role="short", status="APPROVED", duration=36, sha256=digest(source), defects=[],
                      scores={k:dict(score=9, observation="fixture") for k in DIMENSIONS})
        package = dict(video_sha256=digest(source), opening_line="How?", recommended_title="How?",
                       description="Example", video_tags=["science"], category_id="27")
        def reject():
            (bundle/"vertical.mp4").write_bytes(b"rejected")
            (bundle/"vertical.rejected.json").write_text("{}")
            raise ValueError("Rejected export")
        with patch.dict(os.environ, DRY_RUN="true", RESERVED_FORMATS="instagram,shorts",
                        FREE_TIER_ONLY="true", AUTOMATION_STATE_GIT="", QUOTA_STATE_GIT="",
                        GITHUB_RUN_ID="1", GITHUB_SHA="test", DELIVERY_ARTIFACT="fixture",
                        BUDGET_WORKER_ID="", ENABLE_YOUTUBE_LONG_VIDEO="false", GITHUB_STEP_SUMMARY=""), \
                patch.object(delivery, "BUNDLE", bundle), patch.object(delivery, "JOURNAL", self.root/"journal"), \
                patch.object(delivery, "story", side_effect=reject), \
                patch.object(delivery, "validate_subtitles"), \
                patch("fact_short.produce", return_value=(source, dict(part_title="test", caption="test",
                      thumbnail_text="How?", hashtags=[]))), patch.object(delivery, "validate"), \
                patch.object(delivery, "video_covers"), patch.object(delivery, "review_export", return_value=report), \
                patch.object(delivery, "make_package", return_value=package), patch.object(delivery, "send_reel") as ig, \
                patch.object(delivery, "YouTubeUploader") as yt:
            with budget.ledger() as state:
                state["campaigns"] = {"test":dict(worker="fixture", selected=["instagram","shorts"])}
                state["jobs"] = {"fixture:"+d:dict(status="RESERVED") for d in ("instagram","shorts")}
            delivery.prepare("2027-01-15", {}, "1920x1080")
            self.assertFalse((bundle/"vertical.mp4").exists())
            self.assertTrue((bundle/"vertical.rejected.json").exists())
            with self.assertRaisesRegex(RuntimeError, "Partial staging"), redirect_stdout(StringIO()):
                budget.staging_checkpoint("validated")
            with budget.ledger() as state:
                self.assertEqual(set(state["campaigns"]["test"]["approved"]), {"shorts"})
            self.assertFalse((self.root/"staging-validation.json").exists())
            plan = delivery.read(bundle/"plan.json")
            self.assertEqual(delivery.approved_hash(plan, "short"), digest(source))
            (bundle/"short.en.srt").write_text("replaced")
            with self.assertRaisesRegex(ValueError, "sidecar"):
                delivery.approved_hash(plan, "short")
            ig.assert_not_called()
            yt.assert_not_called()

    def test_dry_run_rejects_direct_delivery(self):
        with patch.dict(os.environ, GITHUB_ACTIONS="true", DRY_RUN="true"), \
                self.assertRaisesRegex(budget.BudgetHold, "Dry run"):
            delivery.deliver({}, {}, "test", "run", ["shorts"])

    def test_bilingual_timeline_matches_final_streams(self):
        path = self.root/"vertical.mp4"
        ta, en = path.with_suffix(".ta.srt"), path.with_suffix(".en.srt")
        cue = "1\n00:00:00,200 --> 00:00:03,500\n"
        ta.write_text(cue+"எப்படி?")
        en.write_text(cue+"How?")
        with patch("render_review.streams", return_value=({"duration":4}, {"duration":4})):
            validate_subtitles(path)
            for broken in ("", cue.replace("03,500", "03,000")+"How?", cue+"எப்படி?",
                           cue.replace("03,500", "05,000")+"How?", cue+"How?\n\n"+cue+"Again"):
                en.write_text(broken)
                with self.assertRaises(ValueError):
                    validate_subtitles(path)
        en.write_text(cue+"How?")
        with patch("render_review.streams", return_value=({"duration":12}, {"duration":12})), \
                self.assertRaisesRegex(ValueError, "final speech"):
            validate_subtitles(path)

    def test_voice_gap_is_detected_before_recognition(self):
        path = self.root/"silent.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "anullsrc=r=24000:cl=mono", "-t", "6", str(path)], check=True)
        engine = Mock()
        with self.assertRaisesRegex(TranscriptMismatch, "silence"):
            transcribe_voice([SentenceAudio("Missing", path, 6, 0, "Story")], engine=engine)
        engine.client.models.generate_content.assert_not_called()

    def test_motion_manifest_rejects_relabelled_bytes_and_missing_credit(self):
        paths = [self.root/"a.mp4", self.root/"b.mp4"]
        for path in paths:
            path.write_bytes(b"same shot")
            path.with_suffix(".json").write_text(json.dumps(dict(source=path.name, license="Owned")))
        with self.assertRaisesRegex(ValueError, "Repeated"):
            footage_manifest(paths)
        paths[1].write_bytes(b"new shot")
        self.assertEqual(footage_manifest(paths)[1]["sha256"], digest(paths[1]))
        paths[1].with_suffix(".json").write_text('{"source":"placeholder"}')
        with self.assertRaisesRegex(ValueError, "provenance"):
            footage_manifest(paths)

    def test_daily_rotation_after_explicit_phase_change(self):
        for phase in ("PHASE_2", "PHASE_3"):
            os.environ["PRODUCTION_PHASE"] = phase
            journal = {}
            for date, slot in enumerate("ABAB", 1):
                day = f"2027-02-{date:02}"
                self.assertEqual(cycle.claim(journal, day, day), "new")
                self.assertEqual(journal["cycle"]["current_slot"], slot)
                cycle.complete(journal, dict(destinations=cycle.BUNDLES[slot],
                    receipts={dest: {"id": day+dest} for dest in cycle.BUNDLES[slot]}))
                journal = json.loads(json.dumps(journal))

    def test_directed_clues_are_distinct_moving_and_pilot_only(self):
        original = dict(first_season.pilot(), series_id="third-bell-s1")
        pilot = pilot_motion.direct(original)
        self.assertTrue(pilot_motion.matches(pilot))
        self.assertFalse(pilot_motion.matches(dict(pilot, part_number=2)))
        self.assertFalse(pilot_motion.matches(dict(pilot, series_id="other")))
        self.assertEqual([s["narration"] for s in original["scenes"]], [s["narration"] for s in pilot["scenes"]])
        pilot["scenes"][0]["visual_query"] = "different scene"
        self.assertFalse(pilot_motion.matches(pilot))
        frames = set()
        for shot in pilot_motion.SHOTS:
            a = pilot_motion.frame(shot, 0).resize((90,160)).tobytes()
            self.assertNotEqual(a, pilot_motion.frame(shot, 1).resize((90,160)).tobytes())
            frames.add(a)
        self.assertEqual(len(frames), 6)

    def test_hook_fails_before_body_synthesis(self):
        tts = TTSEngine.__new__(TTSEngine)
        tts._narrator = Mock(purpose="short")
        tts.output_dir = self.root
        with patch.object(tts, "_duration", return_value=2.5), self.assertRaises(HookTimingError):
            tts._generate_natural_audio([{"section":"Hook", "sentences":["Question?"]},
                                         {"section":"Explanation", "sentences":["Body."]}], "test")
        tts._narrator.synthesize.assert_called_once()

    def test_feedback_only_for_comparable_completed_windows(self):
        current = dict(platform="Instagram", content_type="episodic Reel", category="mystery",
                       media_id="new", window_days=7, metrics={"avg_watch_seconds":10})
        history = [dict(current, media_id=i, metrics={"avg_watch_seconds":30}) for i in range(1, 4)]
        with patch.dict(os.environ, PERFORMANCE_SNAPSHOT=json.dumps(dict(current=current, history=history))):
            self.assertIn("first clue", creative_hint("Instagram", "episodic Reel", "mystery"))
            self.assertFalse(creative_hint("Instagram", "episodic Reel", "horror"))
            os.environ["PERFORMANCE_SNAPSHOT"] = json.dumps(dict(current=current, history=history[:2]))
            self.assertFalse(creative_hint("Instagram", "episodic Reel", "mystery"))

    def test_real_vertical_composite_preserves_silence_and_first_frame(self):
        path = self.root/"motion.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=270x480:rate=24:duration=1", "-c:v", "libx264", str(path)], check=True)
        audio = SentenceAudio("எப்படி?", path, 9, 0, "Hook", gap_after_s=0,
                              spoken_cues=[dict(start=.2, end=1.5, text="எப்படி?", en="How?")])
        with patch.object(vertical, "TEMP_DIR", self.root):
            clip = vertical._vertical_narration_clip([path], audio, vertical._THEMES[0], 1080, 1920,
                                                    scenes=[{}], opening="எப்படி?")
            try:
                self.assertEqual(clip.duration, 9)
                first, caption, later = [clip.get_frame(t) for t in (0, 1, 6)]
                self.assertEqual(first.shape, (1920, 1080, 3))
                self.assertTrue((first[250:380] != later[250:380]).any())
                self.assertTrue((first[1150:1360] != caption[1150:1360]).any())
                self.assertEqual(clip.get_frame(4).shape, first.shape)
            finally:
                clip.close()
