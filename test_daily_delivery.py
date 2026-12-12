"""No-network tests of the same delivery path CI uses."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import daily_delivery as delivery
from natural_speech import GeminiNarrator, SpeechUnavailable


class DailyDeliveryTests(unittest.TestCase):
    def test_search_promotes_only_existing_topic_tags(self):
        from discovery import search_ranked_keywords
        keywords = ["SideB", "CassetteTape", "தமிழ்கதை"]
        with patch("discovery.get_youtube_suggestions",
                   return_value=["cassette tape", "unrelated celebrity", "தமிழ்கதை"]):
            self.assertEqual(search_ranked_keywords(keywords), ["CassetteTape", "தமிழ்கதை", "SideB"])
        with patch("discovery.get_youtube_suggestions", return_value=[]):
            self.assertEqual(search_ranked_keywords(keywords), keywords)

    def test_platform_copy_preserves_tamil_and_limits(self):
        from discovery import discovery_copy
        copy = discovery_copy("A"*5200+" #SideB", ["Side B", "#தமிழ்கதை", "sideb", "Cassette",
                              "Recording", "Audio", "Tape", "viral"], shorts=True)
        self.assertLessEqual(len(copy["instagram_caption"]), 2200)
        self.assertLessEqual(len(copy["description"]), 5000)
        self.assertEqual(copy["instagram_caption"].count("#"), 5)
        self.assertIn("#தமிழ்கதை", copy["instagram_caption"])
        self.assertEqual(copy["description"].count("#SideB"), 1)
        self.assertTrue(copy["description"].endswith("#Shorts"))
        self.assertNotIn("viral", copy["tags"])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.path = root / "delivery.json"
        for name, value in (("BUNDLE", root), ("JOURNAL", self.path)):
            ctx = patch.object(delivery, name, value)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.plan = {"day": "2026-12-12", "errors": []}
        for role in ("long", "vertical"):
            path = root / f"{role}.mp4"
            path.write_bytes(role.encode())
            self.plan[role] = {"sha256": delivery._fingerprint(path), "title": role, "description": role}

    def send(self):
        state = json.loads(self.path.read_text()) if self.path.exists() else {}
        delivery.deliver(self.plan, state, "delivery-1", "1", ["youtube", "shorts", "instagram"])

    def test_retry_ingestion_without_reposting_youtube(self):
        with patch.object(delivery, "YouTubeUploader") as yt, patch.object(delivery, "send_reel") as ig:
            yt.return_value.upload_video.side_effect = ["long-id", "short-id"]
            ig.side_effect = [None, "reel-id"]
            with self.assertRaisesRegex(RuntimeError, "retaining"):
                self.send()
            self.send()
            self.send()
            self.assertEqual(yt.return_value.upload_video.call_count, 2)
            self.assertEqual(ig.call_count, 2)
            self.assertEqual(json.loads(self.path.read_text())["last_receipts"]["instagram"]["id"], "reel-id")

    def test_uncertain_publication_is_not_retried(self):
        def interrupted(path, caption, mark):
            mark()
            raise TimeoutError
        with patch.object(delivery, "YouTubeUploader") as yt, patch.object(delivery, "send_reel", side_effect=interrupted) as ig:
            yt.return_value.upload_video.return_value = "confirmed"
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError, "instagram"):
                    self.send()
            ig.assert_called_once()

    def test_staging_failure_uses_direct_ingestion_once(self):
        from unittest.mock import Mock
        storage = Mock()
        storage.client.return_value.upload_file.side_effect = OSError("offline")
        with patch.dict(os.environ, {"REEL_STAGING_BUCKET": "private", "REEL_STAGING_ENDPOINT": ""}), \
                patch.dict("sys.modules", {"boto3": storage}), \
                patch.object(delivery, "InstagramUploader") as client:
            mark = Mock()
            path = self.path.parent / "vertical.mp4"
            delivery.send_reel(path, "Test", mark)
            client.return_value.upload_reel.assert_called_once_with(str(path), "Test", video_url=None,
                                                                  before_publish=mark)

    def test_tts_fallback_stays_on_the_selected_voice(self):
        narrator = GeminiNarrator.__new__(GeminiNarrator)
        narrator.model, narrator.voice = "primary", "Sulafat"
        with patch.dict("os.environ", {"GEMINI_TTS_FALLBACK_MODEL": "companion"}), \
                patch.object(narrator, "_synthesize", side_effect=[SpeechUnavailable(), None]) as call:
            narrator.synthesize("test", Path("unused"), "Story")
            self.assertEqual(call.call_count, 2)
            self.assertEqual((narrator.model, narrator.voice), ("companion", "Sulafat"))

    def test_long_exception_still_prepares_valid_vertical(self):
        with patch.object(delivery, "run_pipeline", side_effect=TimeoutError), \
                patch.object(delivery, "story", return_value=self.plan["vertical"]):
            delivery.prepare("2026-12-12", {"premiere_sent": True}, "1920x1080")
        plan = delivery.read(delivery.BUNDLE / "plan.json")
        self.assertEqual(plan["vertical"], self.plan["vertical"])
        self.assertNotIn("long", plan)
        self.assertTrue(plan["errors"])

    def test_watchdog_repairs_only_inactivity(self):
        root = self.path.parent
        fake = root / "gh"
        fake.write_text('#!/bin/sh\ncase "$*" in *PUT*) echo active > "$STATE";; *) cat "$STATE";; esac\n')
        fake.chmod(0o755)
        env = {**os.environ, "PATH": f"{root}:{os.environ['PATH']}", "STATE": str(root / "status")}
        for initial, mode, expected in [
                ("active", "--repair", "active"),
                ("disabled_manually", "--repair", "disabled_manually"),
                ("disabled_inactivity", "--check", "disabled_inactivity"),
                ("disabled_inactivity", "--repair", "active")]:
            (root / "status").write_text(initial)
            proc = subprocess.run(["bash", str(delivery.ROOT / "scripts/check-schedule.sh"),
                                   "test/repo", mode, "generate_video.yml"], env=env, capture_output=True)
            self.assertEqual((root / "status").read_text().strip(), expected)
            self.assertEqual(proc.returncode, int(expected != "active"))
