import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import free_tier
from gemini_engine import GeminiEngine
from resilience import ContentMiss, RejectedOutput


class FreeTierTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, FREE_TIER_ONLY="true", AUTOMATION_STATE_GIT="",
                                     MODEL_FALLBACK_DAYS="0", PIPELINE_FALLBACK_DAYS="0"))
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch("model_routing.STATE_DIR", Path(root)))
        self.enterContext(patch.object(free_tier, "_usage", {}))

    def test_tts_attempts_are_paced_and_eleventh_is_denied_without_calling_provider(self):
        with patch("free_tier.time.monotonic", return_value=500), patch("free_tier.time.sleep") as sleeper:
            for _ in range(10):
                free_tier.reserve("gemini-3.8-flash-tts")
            with self.assertRaises(ContentMiss):
                free_tier.reserve("gemini-3.8-flash-tts")
            self.assertEqual(sleeper.call_count, 9)
            self.assertGreaterEqual(sleeper.call_args.args[0], 20)
            with self.assertRaises(ContentMiss):
                free_tier.reserve("cloud:gemini-2.5-flash-tts")
            free_tier.reserve("gemini-3.8-flash-lite-tts")

    def test_reference_selection_has_no_billable_search_tool(self):
        engine = GeminiEngine.__new__(GeminiEngine)
        engine.model_name = "gemini-3.5-flash-lite"
        engine.fallback_models, engine.client = [], Mock()
        pages = [dict(title=str(i), url=f"https://example.org/{i}", sentences=[f"{i} first", f"{i} second"])
                 for i in (1, 2)]
        engine.client.models.generate_content.return_value.text = json.dumps([[0, 0], [0, 1], [1, 0], [1, 1]])
        with patch("gemini_engine.fetch_pages", return_value=pages):
            self.assertEqual(len(engine.research_topic({"topic": "Steam engines"})["sources"]), 2)
            with self.assertRaises(RejectedOutput):
                engine.research_topic({"topic": "Recent events", "category": "Trending Topics"})
        self.assertEqual(engine.client.models.generate_content.call_count, 1)
        self.assertNotIn("tools", engine.client.models.generate_content.call_args.kwargs["config"])

    def test_paid_bucket_setting_cannot_override_free_worker(self):
        from daily_delivery import send_reel
        with patch.dict(os.environ, REEL_STAGING_BUCKET="paid", IG_ARTIFACT_VIDEO_URL="", GITHUB_ACTIONS="true"), \
                patch("daily_delivery.InstagramUploader") as ig, patch("boto3.client") as storage:
            with self.assertRaisesRegex(RuntimeError, "staging unavailable"):
                send_reel(Path("unpublished.mp4"), "caption", Mock())
            storage.assert_not_called()
            ig.return_value.upload_reel.assert_not_called()
