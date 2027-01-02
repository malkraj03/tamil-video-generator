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
    def test_rejected_short_cover_does_not_repost_video(self):
        video = delivery.BUNDLE / "short.mp4"
        video.write_bytes(b"short")
        cover = delivery.BUNDLE / "short.cover.jpg"
        cover.write_bytes(b"art")
        self.plan.update(brand_version=2, short=dict(title="Tamil", description="Test",
                         sha256=delivery._fingerprint(video), thumbnail_sha256=delivery._fingerprint(cover)))
        journal = {}
        with patch.object(delivery, "YouTubeUploader") as yt:
            yt.return_value.upload_video.return_value = "short-id"
            yt.return_value.set_thumbnail.return_value = False
            delivery.deliver(self.plan, journal, "delivery-1", "1", ["shorts"])
            delivery.deliver(self.plan, journal, "delivery-1", "1", ["shorts"])
            yt.return_value.set_thumbnail.assert_called_once_with("short-id", str(cover))
            yt.return_value.upload_video.assert_called_once()
            self.assertFalse(journal["last_receipts"]["shorts"]["thumbnail_set"])

    def test_export_approval_from_different_file_blocks_upload(self):
        self.plan["render_review_version"] = 1
        (delivery.BUNDLE / "long.review.json").write_text(json.dumps(
            {"status": "APPROVED", "role": "long", "sha256": "earlier-render"}))
        with patch.object(delivery, "YouTubeUploader") as yt, patch.object(delivery, "send_reel") as ig:
            with self.assertRaisesRegex(RuntimeError, "Incomplete destinations"):
                self.send()
            yt.assert_not_called()
            ig.assert_not_called()

    def test_split_brand_repair_never_cross_posts_reel_as_short(self):
        self.plan["brand_version"] = 2
        with patch.object(delivery, "YouTubeUploader") as yt, patch.object(delivery, "send_reel") as ig:
            yt.return_value.upload_video.return_value = "long-id"
            ig.return_value = "episode-id"
            with self.assertRaisesRegex(RuntimeError, "shorts"):
                self.send()
            pending = delivery.read(self.path)
            self.assertEqual(set(pending["pending"]["receipts"]), {"youtube", "instagram"})
            (delivery.BUNDLE / "plan.json").write_text(json.dumps(self.plan))
            path = delivery.BUNDLE / "short.mp4"
            path.write_bytes(b"independent fact short")
            short = dict(self.plan["vertical"], sha256=delivery._fingerprint(path))
            with patch.dict(os.environ, {"RECOVERED_ARTIFACT": "delivery-1"}), \
                    patch.object(delivery, "facts_short", return_value=short), patch.object(delivery, "story") as story:
                self.assertTrue(delivery.repair_bundle(pending, "1920x1080"))
                yt.return_value.upload_video.return_value = "fact-id"
                delivery.deliver(delivery.read(delivery.BUNDLE / "plan.json"), pending, "replacement", "2", [])
            self.assertEqual(Path(yt.return_value.upload_video.call_args.args[0]), path)
            ig.assert_called_once()
            story.assert_not_called()
            self.assertEqual(pending["last_receipts"]["instagram"]["id"], "episode-id")

    def test_original_bundle_retry_checks_receipt_before_any_other_upload(self):
        plan = self.plan
        old_hash = plan["vertical"]["sha256"]
        path = delivery.BUNDLE / "vertical.mp4"
        path.write_bytes(b"different vertical")
        plan["vertical"]["sha256"] = delivery._fingerprint(path)
        state = {"pending": {"day": plan["day"], "artifact": "original",
                             "destinations": ["youtube", "shorts", "instagram"],
                             "receipts": {"shorts": {"id": "already-live", "sha256": old_hash}}}}
        with patch.object(delivery, "YouTubeUploader") as yt, patch.object(delivery, "send_reel") as ig:
            with self.assertRaisesRegex(ValueError, "previously attempted"):
                delivery.deliver(plan, state, "original", "2", [])
            yt.assert_not_called()
            ig.assert_not_called()
        self.assertNotIn("completed_day", state)

    def test_runner_missing_oauth_never_reads_local_token(self):
        with patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "YOUTUBE_REFRESH_TOKEN": ""}), \
                patch("youtube_uploader.os.path.exists", side_effect=AssertionError("local auth attempted")):
            with self.assertRaisesRegex(ValueError, "no interactive login"):
                delivery.YouTubeUploader()

    def test_prepare_can_resume_when_both_formats_failed_before_publish(self):
        journal = {}
        with patch.dict(os.environ, {"AUTOMATION_STATE_GIT": "fixture", "DRY_RUN": "false",
                                    "DELIVERY_ARTIFACT": "first", "DISABLE_3D_PREMIERE": "true"}), \
                patch("daily_state.checkpoint"), patch.object(delivery, "add_long", side_effect=TimeoutError), \
                patch.object(delivery, "facts_short", side_effect=TimeoutError), \
                patch.object(delivery, "story", autospec=True, side_effect=TimeoutError):
            with self.assertRaises(RuntimeError):
                delivery.prepare("2026-12-12", journal, "1920x1080")
            restored = delivery.read(self.path)
            with patch.dict(os.environ, {"DELIVERY_ARTIFACT": "second"}), \
                    patch.object(delivery, "story", return_value=self.plan["vertical"]):
                delivery.prepare("2026-12-13", restored, "1920x1080")
            plan = delivery.read(delivery.BUNDLE / "plan.json")
            self.assertEqual((plan["day"], plan["generation_key"]), ("2026-12-12", "first"))

    def test_missing_vertical_stays_pending_and_resumes_with_original_long_receipt(self):
        vertical = self.plan.pop("vertical")
        self.plan["errors"] = ["No vertical format passed validation"]
        with patch.object(delivery, "YouTubeUploader") as yt, \
                patch.object(delivery, "send_reel", return_value="reel"):
            yt.return_value.upload_video.side_effect = ["long", "short"]
            with self.assertRaisesRegex(RuntimeError, "shorts, instagram"):
                self.send()
            state = delivery.read(self.path)
            self.assertNotIn("completed_day", state)
            (delivery.BUNDLE / "plan.json").write_text(json.dumps(self.plan))
            with patch.dict(os.environ, {"RECOVERED_ARTIFACT": "delivery-1", "DISABLE_3D_PREMIERE": "true"}), \
                    patch.object(delivery, "story", return_value=vertical):
                self.assertTrue(delivery.repair_bundle(state, "1920x1080"))
                delivery.deliver(delivery.read(delivery.BUNDLE / "plan.json"), state, "new", "2", [])
            self.assertEqual(yt.return_value.upload_video.call_count, 2)
            self.assertEqual(state["last_receipts"]["youtube"]["id"], "long")

    def test_bucket_outage_uses_hosted_artifact_on_actions(self):
        from unittest.mock import Mock
        storage = Mock()
        storage.client.return_value.upload_file.side_effect = OSError("offline")
        url = "https://example.invalid/verified-mp4"
        with patch.dict(os.environ, {"REEL_STAGING_BUCKET": "bucket", "REEL_STAGING_ENDPOINT": "",
                                     "GITHUB_ACTIONS": "true", "IG_ARTIFACT_VIDEO_URL": url}), \
                patch.dict("sys.modules", {"boto3": storage}), patch.object(delivery, "InstagramUploader") as client:
            delivery.send_reel(delivery.BUNDLE / "vertical.mp4", "story", Mock())
            self.assertEqual(client.return_value.upload_reel.call_args.kwargs["video_url"], url)

    def test_only_missing_long_failure_stops_at_repair_not_publish(self):
        self.plan.pop("long")
        (delivery.BUNDLE / "plan.json").write_text(json.dumps(self.plan))
        pending = {"artifact": "old", "day": self.plan["day"],
                   "destinations": ["youtube", "shorts", "instagram"],
                   "receipts": {"shorts": {"id": "short"}, "instagram": {"id": "reel"}}}
        with patch.dict(os.environ, {"RECOVERED_ARTIFACT": "old"}), \
                patch.object(delivery, "add_long", side_effect=ValueError("fixture")):
            with self.assertRaisesRegex(RuntimeError, "other destinations already confirmed"):
                delivery.repair_long({"pending": pending}, "1920x1080")
            del pending["receipts"]["instagram"]
            self.assertFalse(delivery.repair_long({"pending": pending}, "1920x1080"))

    def test_actions_requires_hosted_reel_without_reposting_binary(self):
        from unittest.mock import Mock
        path = delivery.BUNDLE / "vertical.mp4"
        url = "https://example.invalid/raw-reel"
        mark = Mock()
        with patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "REEL_STAGING_BUCKET": "",
                                     "IG_ARTIFACT_VIDEO_URL": ""}), \
                patch.object(delivery, "InstagramUploader") as client:
            with self.assertRaisesRegex(RuntimeError, "HTTPS staging unavailable"):
                delivery.send_reel(path, "story", mark)
            client.return_value.upload_reel.assert_not_called()
            with patch.dict(os.environ, {"IG_ARTIFACT_VIDEO_URL": url}):
                delivery.send_reel(path, "story", mark, 1000)
            client.return_value.upload_reel.assert_called_once_with(str(path), "story",
                video_url=url, before_publish=mark, thumb_offset=1000)

    def test_reel_url_probes_anonymously_and_rejects_zip(self):
        from unittest.mock import MagicMock, Mock
        from scripts.resolve_reel_url import resolve
        path = delivery.BUNDLE / "vertical.mp4"
        prefix = b"\x00\x00\x00\x20ftyp" + bytes(24)
        path.write_bytes(prefix)
        env = dict(GITHUB_REPOSITORY="test/project", REEL_ARTIFACT_ID="123", GH_TOKEN="fixture")
        url = "https://example.invalid/signed"
        redirect = Mock(status_code=302, headers={"Location": url})
        for data in (prefix, b"PK"):
            probe = MagicMock()
            probe.__enter__.return_value.status_code = 206
            probe.__enter__.return_value.iter_content.return_value = iter([data])
            with patch("scripts.resolve_reel_url.requests.get", side_effect=[redirect, probe]) as get:
                if data == prefix:
                    self.assertEqual(resolve(env, path), url)
                else:
                    with self.assertRaisesRegex(ValueError, "raw MP4"):
                        resolve(env, path)
                self.assertNotIn("Authorization", get.call_args.kwargs["headers"])

    def test_reel_retries_transient_ingestion_but_not_publication(self):
        import requests
        from unittest.mock import Mock
        from instagram_uploader import InstagramUploader
        client = InstagramUploader("fixture", "account")
        url = "https://example.invalid/vertical.mp4"
        created = Mock(status_code=200, text="{}", **{"json.return_value": {"id": "container"}})
        ready = Mock(status_code=200, text="{}", **{"json.return_value": {"status_code": "FINISHED"}})
        with patch("instagram_uploader.requests.post", side_effect=[
                requests.Timeout(), created, requests.Timeout()]) as post, \
                patch("instagram_uploader.requests.get", return_value=ready), \
                patch("instagram_uploader.time.sleep"):
            self.assertIsNone(client.upload_reel(str(delivery.BUNDLE / "vertical.mp4"), "story",
                                                 video_url=url))
            self.assertEqual(post.call_count, 3)

    def test_missing_long_recovery_keeps_existing_short(self):
        vertical = self.plan["vertical"]
        long = self.plan.pop("long")
        self.plan["errors"] = ["Long-form generation failed"]
        (delivery.BUNDLE / "plan.json").write_text(json.dumps(self.plan))
        receipt = {"sha256": vertical["sha256"], "id": "published-short"}
        state = {"pending": {"run_id": "1", "artifact": "old", "day": self.plan["day"],
                             "destinations": ["youtube", "shorts", "instagram"],
                             "receipts": {"shorts": receipt}}}
        with patch.dict(os.environ, {"RECOVERED_ARTIFACT": "old"}), \
                patch.object(delivery, "add_long", side_effect=lambda p, _: p.update(long=long)), \
                patch.object(delivery, "YouTubeUploader") as yt, \
                patch.object(delivery, "send_reel", return_value="reel-id"):
            self.assertTrue(delivery.repair_long(state, "1920x1080"))
            yt.return_value.upload_video.return_value = "long-id"
            delivery.deliver(delivery.read(delivery.BUNDLE / "plan.json"), state, "new", "2", [])
            yt.return_value.upload_video.assert_called_once()
        self.assertEqual(state["last_receipts"]["shorts"], receipt)

    def test_alert_disconnect_before_login_uses_starttls_not_plaintext(self):
        import smtplib
        from scripts.email_failure import notify
        env = dict(ALERT_GMAIL_ADDRESS="alerts@example.invalid", ALERT_GMAIL_APP_PASSWORD="fixture",
                   GITHUB_REPOSITORY="test/repo", GITHUB_RUN_ID="1", GITHUB_RUN_ATTEMPT="2",
                   GITHUB_SERVER_URL="https://github.com")
        with patch("smtplib.SMTP_SSL", side_effect=smtplib.SMTPServerDisconnected), \
                patch("smtplib.SMTP") as smtp:
            notify(env)
            self.assertEqual([call[0] for call in smtp.return_value.method_calls],
                             ["starttls", "login", "send_message", "close"])
        with patch("smtplib.SMTP_SSL") as tls, patch("smtplib.SMTP") as smtp:
            tls.return_value.send_message.side_effect = smtplib.SMTPServerDisconnected
            with self.assertRaisesRegex(SystemExit, "not resending"):
                notify(env)
            smtp.assert_not_called()

    def test_https_alert_never_uses_smtp_or_replays_uncertain_send(self):
        import json
        from scripts.email_failure import notify
        env = dict(ALERT_GMAIL_ADDRESS="alerts@example.invalid", ALERT_RESEND_API_KEY="fixture",
                   ALERT_RESEND_FROM="sender@example.invalid", GITHUB_REPOSITORY="test/repo",
                   GITHUB_RUN_ID="12", GITHUB_RUN_ATTEMPT="2", GITHUB_SERVER_URL="https://github.com")
        with patch("scripts.email_failure.http.client.HTTPSConnection") as factory, \
                patch("smtplib.SMTP_SSL") as smtp:
            conn = factory.return_value
            conn.getresponse.return_value.status = 200
            notify(env)
            _, path, payload, headers = conn.request.call_args.args
            self.assertEqual(path, "/emails")
            self.assertEqual(json.loads(payload)["to"], ["alerts@example.invalid"])
            self.assertNotIn("fixture", payload)
            self.assertEqual(headers["Idempotency-Key"], "alert-test-repo-12-2")
            conn.getresponse.side_effect = TimeoutError()
            with self.assertRaisesRegex(SystemExit, "not resending"):
                notify(env)
            self.assertEqual(conn.request.call_count, 2)
            smtp.assert_not_called()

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

    def test_reel_prioritizes_episode_tags_and_keeps_a_tamil_search_term(self):
        from discovery import discovery_copy
        terms = ["ViralReels", "TempleBell", "VillageClock", "MissingBell", "ClockRepair",
                 "FamilyMystery", "கோவில்மணி", "TamilMystery", "OldClock", "BellSound", "VillageStory"]
        copy = discovery_copy("Original fiction", terms, fiction=True, shorts=True)
        self.assertEqual(copy["instagram_caption"].splitlines()[-1],
                         "#TempleBell #VillageClock #MissingBell #ClockRepair #கோவில்மணி")
        self.assertEqual(len(copy["description"].splitlines()[-1].split()), 11)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch("model_routing.STATE_DIR", root))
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
        with patch.dict(os.environ, {"REEL_STAGING_BUCKET": "private", "REEL_STAGING_ENDPOINT": "",
                                     "GITHUB_ACTIONS": "false", "IG_ARTIFACT_VIDEO_URL": ""}), \
                patch.dict("sys.modules", {"boto3": storage}), \
                patch.object(delivery, "InstagramUploader") as client:
            mark = Mock()
            path = self.path.parent / "vertical.mp4"
            delivery.send_reel(path, "Test", mark)
            client.return_value.upload_reel.assert_called_once_with(str(path), "Test", video_url=None,
                                                                  before_publish=mark)

    def test_tts_fallback_stays_on_the_selected_voice(self):
        narrator = GeminiNarrator.__new__(GeminiNarrator)
        narrator.cache_dir, narrator.purpose, narrator.primary_model = self.path.parent, "facts", "primary"
        narrator.model, narrator.voice = "primary", "Sulafat"
        with patch.dict("os.environ", {"GEMINI_TTS_FALLBACK_MODEL": "companion"}), \
                patch.object(narrator, "_synthesize", side_effect=[SpeechUnavailable(), None]) as call:
            narrator.synthesize("test", Path("unused"), "Story")
            self.assertEqual(call.call_count, 2)
            self.assertEqual((narrator.model, narrator.voice), ("companion", "Sulafat"))

    def test_editorial_retry_keeps_identical_narration_and_shot_queries(self):
        from generate_once import _editorial_plan
        from unittest.mock import Mock
        checkpoint = self.path.parent / "editorial" / "release.json"
        gemini = Mock()
        gemini.generate_topic.return_value = {"topic": "ELIZA"}
        urls = ["https://example.org/eliza"]
        gemini.research_topic.side_effect = lambda topic: {**topic, "sources": urls,
            "evidence": [dict(note="Hello ELIZA.", sources=urls)]}
        gemini.generate_script.return_value = "[SECTION: Hook] Hello ELIZA."
        gemini.generate_scene_queries.return_value = ["computer terminal"]
        from editorial_review import CRITERIA
        gemini.generate_metadata.return_value = {"title": "ELIZA"}
        verdict = {"scores": dict.fromkeys(CRITERIA, 9), "fixes": [], "unsupported_claims": [], "warnings": []}
        audit = dict(checks=[dict(scene=0, status="supported", sources=[0], issues=[])])
        director = dict(shots=[dict(scene=0, action="Terminal prints greeting", aligned=True,
            visual_value=True, animation=True, transition=True, language=True, fix="")])
        with patch("editorial_review.request", side_effect=list(map(json.dumps, [verdict, audit, director]))):
            first = _editorial_plan(gemini, checkpoint)
        fresh_runner = Mock()
        self.assertEqual(_editorial_plan(fresh_runner, checkpoint), first)
        self.assertFalse(fresh_runner.mock_calls)

    def test_long_exception_still_prepares_valid_vertical(self):
        with patch.object(delivery, "run_pipeline", side_effect=TimeoutError), \
                patch.object(delivery, "facts_short", side_effect=TimeoutError), \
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
