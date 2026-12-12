"""No-network tests of the same delivery path CI uses."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import daily_delivery as delivery
from natural_speech import GeminiNarrator, SpeechUnavailable


class DailyDeliveryTests(unittest.TestCase):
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

    def test_tts_fallback_stays_on_the_selected_voice(self):
        narrator = GeminiNarrator.__new__(GeminiNarrator)
        narrator.model, narrator.voice = "primary", "Sulafat"
        with patch.dict("os.environ", {"GEMINI_TTS_FALLBACK_MODEL": "companion"}), \
                patch.object(narrator, "_synthesize", side_effect=[SpeechUnavailable(), None]) as call:
            narrator.synthesize("test", Path("unused"), "Story")
            self.assertEqual(call.call_count, 2)
            self.assertEqual((narrator.model, narrator.voice), ("companion", "Sulafat"))
