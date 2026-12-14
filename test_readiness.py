"""Offline scheduled-worker rehearsal: no provider access or publication."""
import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import daily_cycle as cycle
import production_budget as budget
import shorts_engine as vertical
from seo_performance import creative_hint
from tts_engine import HookTimingError, SentenceAudio, TTSEngine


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
            budget.staging_preflight()
            motion.assert_called_once()
            engine.return_value.load_state.return_value = {"pending_episode": {"part_number": 1}, "next_part_index": 0}
            with patch.dict(os.environ, GITHUB_ENV=str(self.root/"env")):
                budget.staging_preflight()
            self.assertEqual((self.root/"env").read_text().strip(), "STAGING_HELD_FORMATS=instagram")
            motion.side_effect = ValueError("No footage")
            with self.assertRaisesRegex(ValueError, "footage"):
                budget.staging_preflight()
            self.assertFalse((self.root/"budget-staging.json").exists())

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
