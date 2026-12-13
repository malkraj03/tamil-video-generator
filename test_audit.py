"""Regression checks use isolated state and never send mail or publish media."""
import json
import os
import subprocess
import sys
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from daily_state import save
from database import VideoDatabase
from scripts.email_failure import notify
from scripts.failure_context import describe


class AuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_database_retains_publication_id_after_status_only_update_and_restart(self):
        path = str(self.root / "videos.db")
        db = VideoDatabase(path)
        row = db.add_video("fixture", "", "long.mp4")
        db.update_video_status(row, "published", "platform-id")
        old = db.get_video(row)
        VideoDatabase(path).update_video_status(row, "verified")
        after = VideoDatabase(path).get_video(row)
        self.assertEqual((after["video_id"], after["published_at"]), (old["video_id"], old["published_at"]))

    def test_cleanup_preserves_pending_shared_and_unrelated_files(self):
        from contextlib import chdir
        with chdir(self.root):
            Path("videos").mkdir()
            db = VideoDatabase("scratch.db")
            for path, media_id in (("videos/old.mp4", "old"), ("videos/shared.mp4", "shared"),
                                   ("videos/shared.mp4", None), ("videos/pending.mp4", None), ("config.json", "bad")):
                Path(path).write_text("fixture")
                db.add_video("test", "", path, video_id=media_id)
            with sqlite3.connect("scratch.db") as conn:
                conn.execute("UPDATE videos SET created_at='2000-01-01'")
            db.cleanup_old_files()
            self.assertFalse(Path("videos/old.mp4").exists())
            self.assertTrue(all(Path(p).is_file() for p in ("videos/shared.mp4", "videos/pending.mp4", "config.json")))

    def test_local_git_checkpoint_roundtrip_on_fresh_worker(self):
        origin, writer, reader = (self.root / p for p in ("origin", "writer", "reader"))
        def git(*args):
            subprocess.run(["git", *map(str, args)], check=True, capture_output=True)
        git("init", "--bare", origin)
        git("init", "-b", "automation-state", writer)
        git("-C", writer, "config", "user.email", "fixture@example.invalid")
        git("-C", writer, "config", "user.name", "fixture")
        git("-C", writer, "config", "commit.gpgsign", "false")
        git("-C", writer, "remote", "add", "origin", origin)
        journal = {"pending": {"receipts": {"instagram": {"status": "publishing", "sha256": "fixture"}}}}
        with patch.dict(os.environ, AUTOMATION_STATE_GIT=str(writer), STATE_ENCRYPTION_KEY="fixture"):
            save(self.root / "delivery.json", journal)
        git("clone", "-b", "automation-state", origin, reader)
        snapshot = reader / "delivery.json.enc"
        self.assertNotIn(b"receipts", snapshot.read_bytes())
        dest = self.root / "restored"
        subprocess.run([sys.executable, str(Path(__file__).with_name("daily_state.py"))], check=True,
                       env=dict(os.environ, AUTOMATION_STATE_GIT=str(reader), AUTOMATION_STATE_DIR=str(dest),
                                STATE_ENCRYPTION_KEY="fixture"))
        self.assertEqual(json.loads((dest / "delivery.json").read_text()), journal)

    def test_notifications_link_incident_without_raw_provider_text(self):
        (self.root / "delivery.json").write_text(json.dumps({"pending": {"day": "2026-12-13",
            "destinations": ["instagram", "youtube"], "receipts": {"instagram": {"status": "publishing"}}}}))
        (self.root / "resilience.json").write_text(json.dumps({"providers": {"speech/model": dict(last_failure=5,
            circuit="OPEN", reason="rate_limit", consecutive_failures=2, status_code=429, next_attempt=2000,
            error="secret request text")}}))
        context = describe(self.root, 1)
        with patch("smtplib.SMTP_SSL") as smtp:
            notify(dict(ALERT_GMAIL_ADDRESS="audit@example.invalid", ALERT_GMAIL_APP_PASSWORD="fake-password",
                        GITHUB_REPOSITORY="test/repo", GITHUB_RUN_ID="12", GITHUB_RUN_ATTEMPT="1",
                        GITHUB_SERVER_URL="https://github.com", FAILED_STAGE="generation", DELIVERY_DIAGNOSTIC=context))
            msg = smtp.return_value.send_message.call_args.args[0].get_content()
            for expected in ("manual reconciliation", "429", "OPEN", "2026-12-13", "/runs/12/attempts/1"):
                self.assertIn(expected, msg)
            self.assertNotIn("secret request text", msg)
            self.assertNotIn("fake-password", msg)
        self.assertEqual(describe(self.root, 1, warnings_only=True), "")
        health = json.loads((self.root / "resilience.json").read_text())
        health["providers"]["speech/model"]["history"] = [[5, "rate_limit", "OPEN"]]
        (self.root / "resilience.json").write_text(json.dumps(health))
        self.assertIn("429", describe(self.root, 1, warnings_only=True))
        self.assertEqual(describe(self.root, 6, warnings_only=True), "")

    def test_missing_legacy_audio_never_yields_partial_mix(self):
        from tts_generator import TamilTTSGenerator
        with self.assertRaisesRegex(ValueError, "unreadable"):
            TamilTTSGenerator._combine_audio_files(None, [self.root / "missing.mp3"])

    def test_final_gate_rejects_slow_slideshow_bad_codec_and_desync(self):
        from render_review import check_encoding
        v = dict(codec_name="h264", avg_frame_rate="30000/1001", width=1080, height=1920, duration="50")
        a = dict(codec_name="aac", channels=2, sample_rate="48000", duration="50.01")
        for role in ("short", "vertical"):
            with patch("render_review.streams", return_value=(v, a)):
                self.assertEqual(check_encoding("fixture", role), 50)
            for video, audio in ((dict(v, avg_frame_rate="1/1"), a), (dict(v, codec_name="mpeg4"), a),
                                 (v, dict(a, duration="49")), (v, dict(a, duration="nan"))):
                with patch("render_review.streams", return_value=(video, audio)), self.assertRaises(ValueError):
                    check_encoding("fixture", role)
        with patch("render_review.streams", return_value=(dict(v, duration="95"), dict(a, duration="95"))):
            self.assertEqual(check_encoding("fixture", "explainer"), 95)
            with self.assertRaises(ValueError):
                check_encoding("fixture", "vertical")

    def test_simultaneous_half_open_workers_only_get_one_lease(self):
        from resilience import Manager
        with patch.dict(os.environ, AUTOMATION_STATE_GIT=""):
            mgr = Manager(self.root)
            with mgr.transaction() as state:
                mgr.entry(state, "speech/test").update(circuit="OPEN", next_attempt=0)
            barrier = Barrier(4)
            def worker(_):
                barrier.wait(timeout=10)
                return Manager(self.root).admit("speech/test", True)
            with ThreadPoolExecutor(4) as pool:
                self.assertEqual(sum(v is not None for v in pool.map(worker, range(4))), 1)

    def test_worker_memory_exhaustion_does_not_call_second_provider(self):
        from resilience import Manager
        attempted = []
        def exhausted(provider):
            attempted.append(provider)
            raise MemoryError
        with patch.dict(os.environ, AUTOMATION_STATE_GIT=""), self.assertRaises(MemoryError):
            Manager(self.root).run("render", ["a", "b"], "a", exhausted)
        self.assertEqual(attempted, ["a"])

    def test_three_role_handoff_survives_lost_reel_ingest_and_replays_only_missing_role(self):
        import daily_delivery as delivery
        from render_review import DIMENSIONS, digest
        plan = dict(day="2026-12-13", brand_version=2, render_review_version=1, errors=[])
        for role in ("long", "short", "vertical"):
            path = self.root / f"{role}.mp4"
            path.write_bytes(role.encode())
            plan[role] = dict(title=role, description=role, sha256=digest(path))
            path.with_suffix(".review.json").write_text(json.dumps(dict(role=role, status="APPROVED", sha256=digest(path),
                defects=[], scores={k: dict(score=9, observation="fixture") for k in DIMENSIONS})))
        journal = self.root / "delivery.json"
        with patch.object(delivery, "BUNDLE", self.root), patch.object(delivery, "JOURNAL", journal), \
                patch("model_routing.STATE_DIR", self.root), patch.dict(os.environ, AUTOMATION_STATE_GIT=""), \
                patch.object(delivery, "YouTubeUploader") as youtube, patch.object(delivery, "send_reel") as instagram:
            youtube.return_value.upload_video.side_effect = ["long-id", "short-id"]
            instagram.side_effect = [None, "reel-id"]
            with self.assertRaisesRegex(RuntimeError, "instagram"):
                delivery.deliver(plan, {}, "bundle", "1", ["youtube", "shorts", "instagram"])
            interrupted = json.loads(journal.read_text())
            self.assertNotIn("completed_day", interrupted)
            delivery.deliver(plan, interrupted, "bundle", "1", [])
            done = json.loads(journal.read_text())
            self.assertEqual({k: v["id"] for k, v in done["last_receipts"].items()},
                             dict(youtube="long-id", shorts="short-id", instagram="reel-id"))
            self.assertEqual(youtube.return_value.upload_video.call_count, 2)
            self.assertEqual(instagram.call_count, 2)
