"""No network, model downloads or live platform actions."""
import base64
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import wave
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import campaign
import daily_cycle
import daily_delivery as delivery
import editorial_review
import gemini_engine
import instagram_story_engine
import render_review
import seo_package
import studio
import studio_ai as ai
import studio_feedback
import studio_media
from seo_performance import creative_hint
from resilience import RejectedOutput, WaitingForProvider
from video_engine import score_cues


class StudioTests(unittest.TestCase):
    def test_release_narration_covers_every_approved_word_in_order(self):
        scenes = [dict(narration="மணி அடித்தது."), dict(narration="பதில் இல்லை.")]
        script = "[SECTION: Hook]\nமணி அடித்தது.\n[SECTION: Conclusion]\nபதில் இல்லை."
        studio.verify_narration(script, scenes, documentary=True)
        for altered in (scenes[::-1], scenes[:1], scenes + scenes, [scenes[0], dict(narration="பதில் வந்தது.")]):
            with self.assertRaisesRegex(ValueError, "differs"):
                studio.verify_narration(script, altered, documentary=True)
        with self.assertRaisesRegex(ValueError, "differs"):
            studio.verify_narration("0. " + script, scenes, documentary=True)
        with self.assertRaisesRegex(ValueError, "differs"):
            studio.verify_narration(script, scenes)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        policy = {k: [k] for k in ("writer", "editor", "seo", "seo_review", "asr", "speech",
                                   "av_review", "moderation")}
        policy["writer"].append("backup")
        policy["voices"] = dict(Charon="a", Sulafat="b")
        self.enterContext(patch.object(ai, "_unavailable", set()))
        policy["limits"] = {m: dict(minute=2, day=3, month=4, digest=m, context=32768)
                            for names in policy.values() for m in names}
        policy["qualified_for_tamil_and_commercial_use"] = True
        self.enterContext(patch.dict(os.environ, STUDIO_MODE="local", STUDIO_HOME=str(self.root),
            STUDIO_POLICY=json.dumps(policy), DRY_RUN="true", STUDIO_RECOVERY="false", PRODUCTION_FORMAT="shorts",
            GITHUB_SHA="test", STUDIO_STAGE_DIR=str(self.root), STAGING_CAMPAIGN="false", TTS_PROVIDER="local",
            COST_MODE="ZERO_BUDGET", ENABLE_YOUTUBE_SHORTS="true", ENABLE_INSTAGRAM_REELS="false",
            ENABLE_YOUTUBE_LONG_VIDEO="false", ENABLE_AUTONOMOUS_PUBLISHING="true", PRODUCTION_PHASE="PHASE_3",
            AUTOMATION_STATE_GIT="", GEMINI_API_KEY=""))
        self.enterContext(patch.object(delivery, "BUNDLE", self.root / "bundle"))
        self.enterContext(patch.object(delivery, "JOURNAL", self.root / "journal.json"))
        self.enterContext(patch("studio.config.TEMP_DIR", self.root))
        self.enterContext(patch("studio.Manager.guard"))

    def test_preflight_retries_without_spending_or_claiming(self):
        now = daily_cycle.scheduled_time("2026-12-31")
        with patch("studio_ai.requests.Session") as factory, patch("studio_ai._worker", return_value="ready"):
            session = factory.return_value.__enter__.return_value
            session.get.return_value.json.return_value = {"models": [
                dict(name=m, digest=m) for m in ai.policy()["limits"] if m != "writer"]}
            info = session.post.return_value.json
            info.return_value = {"capabilities": ["completion"]}
            with self.assertRaisesRegex(WaitingForProvider, "seo, seo_review"):
                studio.prepare({}, now, "first")
            saved = delivery.read(delivery.JOURNAL)
            self.assertEqual(saved, {"preflight_day": "2026-12-31"})
            self.assertFalse((self.root / "usage.db").exists())
            info.return_value = {"capabilities": ["completion", "vision"]}
            with patch.dict(os.environ, STUDIO_RECOVERY="true"), \
                    patch.object(delivery, "facts_short", side_effect=WaitingForProvider) as make, \
                    self.assertRaises(WaitingForProvider):
                studio.prepare(saved, now, "second")
            make.assert_called_once()
            with patch.object(ai, "_ollama", return_value="text") as send:
                ai.invoke("writer", {})
                self.assertEqual(send.call_args.args[0], "backup")

    def test_asr_decodes_recording_without_metadata_or_script(self):
        clip = io.BytesIO()
        with wave.open(clip, "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", ""))
            wav.writeframes(b"\x00\x20" * 24000)
        recognizer = Mock()
        recognizer.transcribe.return_value = ([SimpleNamespace(words=[
            SimpleNamespace(start=.1, end=.9, word=" நிலா")])], None)
        with patch.dict(sys.modules, faster_whisper=SimpleNamespace(WhisperModel=Mock(return_value=recognizer))):
            result = studio_media.transcribe(self.root, dict(audio=base64.b64encode(clip.getvalue())))
        samples, = recognizer.transcribe.call_args.args
        self.assertEqual(samples.shape, (16000,))
        self.assertAlmostEqual(float(samples[500]), .25, places=4)
        self.assertEqual(json.loads(result)[0]["text"], "நிலா")

    def test_import_without_google_genai(self):
        subprocess.run([sys.executable, "-c", """
import sys
sys.modules['google.genai'] = None
import studio, gemini_engine, instagram_story_engine
assert gemini_engine.GeminiEngine().client is None
assert instagram_story_engine.InstagramStoryEngine().client is None
"""], check=True)

    def test_dynamic_season_and_continuity(self):
        engine = instagram_story_engine.InstagramStoryEngine()
        engine.state_file = self.root / "season.json"
        with patch.object(engine, "generate_series_outline", return_value={
                "parts": [{"part_number": 1}], "one_line_hook": "A new clue"}) as write, \
                patch("first_season.outline", side_effect=AssertionError):
            self.assertEqual(engine.ensure_active_series(), engine.ensure_active_series())
            write.assert_called_once()

    def test_outage_budget_and_circuit_persist(self):
        with patch("studio_ai._ollama", side_effect=[TimeoutError(), "ok", "ok"]) as send:
            for _ in range(2):
                self.assertEqual(gemini_engine._generate_with_retry(None, "local", "test"), "ok")
            with self.assertRaises(WaitingForProvider):
                ai.invoke("writer", {})
            self.assertEqual([c.args[0] for c in send.call_args_list], ["writer", "backup", "backup"])
        with closing(sqlite3.connect(self.root / "usage.db")) as db:
            self.assertEqual(db.execute("SELECT count(*),sum(fallback) FROM calls").fetchone(), (3, 2))

    def test_limits_reset_independently(self):
        limits = dict(minute=1, day=2, month=3)
        def charge(t):
            return ai.reserve("voice", "speech", limits, False, t)
        self.assertEqual([charge(t) for t in (0, 30, 62, 122, 86400, 86500, 32*86400)],
                         [True, False, True, False, True, False, True])

    def test_approval_requires_independent_model_and_moderation(self):
        card = json.dumps(dict(scores=dict.fromkeys(editorial_review.CRITERIA, 9),
                               warnings=[], unsupported_claims=[], fixes=[]))
        with patch("studio_ai._ollama", side_effect=[card, '{"safe":false,"issues":["copied"]}']) as ask, \
                self.assertRaises(RejectedOutput):
            editorial_review.approve(gemini_engine.GeminiEngine(), "fiction", {}, {}, Mock(), factual=False)
        self.assertEqual([c.args[0] for c in ask.call_args_list], ["editor", "moderation"])
        policy = ai.policy()
        policy["limits"]["editor"]["digest"] = "backup"
        with patch.dict(os.environ, STUDIO_POLICY=json.dumps(policy)), self.assertRaises(ValueError):
            ai.policy()

    def test_short_needs_cited_sources_not_just_a_bibliography(self):
        urls = ["https://en.wikipedia.org/a", "https://ta.wikipedia.org/b", "https://science.nasa.gov/moon"]
        evidence = [dict(note="facts", sources=[url]) for url in urls]
        for refs in ([0], [0, 1], [0, -1], [0, True], [0, 2, 2], None):
            with self.assertRaises(RejectedOutput):
                editorial_review.check_short_sources([dict(evidence_ids=refs)], evidence, urls)
        editorial_review.check_short_sources([dict(evidence_ids=[0, 2])], evidence, urls)

    def test_short_audit_sees_only_the_cited_evidence_for_each_shot(self):
        urls = ["https://a.org", "https://b.org"]
        context = dict(sources=urls, evidence=[dict(note=n, sources=[url]) for n, url in
                       zip(("first source", "second source"), urls)])
        draft = dict(scenes=[dict(narration="hook?"), dict(narration="second claim", evidence_ids=[1]),
                             dict(narration="first claim", evidence_ids=[0])])
        card = dict(scores=dict.fromkeys(editorial_review.CRITERIA, 10), warnings=[], unsupported_claims=[], fixes=[])
        transition = dict(checks=[dict(scene=0, status="no_claim", sources=[], issues=[])])
        claim = dict(checks=[dict(scene=0, status="supported", sources=[0], issues=[])])
        with patch("editorial_review.request", side_effect=list(map(json.dumps, [card, transition, claim, claim]))) as ask, \
                patch("studio_ai.moderate", return_value=ai.identity(draft)):
            editorial_review.approve(Mock(), "facts Short", draft, context, Mock(), factual=True, vertical=True)
        second = ask.call_args_list[2].args[1]
        self.assertIn("second source", second)
        self.assertNotIn("first source", second)
        self.assertNotIn("first claim", second)

    def test_claim_audit_rejects_incomplete_checks_and_unlinked_digits(self):
        notes = ["In 1990 there were 12 wells.", "In 2020 there were 7 wells."]
        scenes = [dict(narration="1990ல் பன்னிரண்டு கிணறுகள்.", evidence_ids=[0])]
        check = dict(scene=0, sources=[0], status="supported", issues=[])
        def evaluate(checks):
            return editorial_review.claim_issues(json.dumps(dict(checks=checks)), scenes, notes)
        self.assertEqual(evaluate([check]), [])
        for checks in ([], [check, check], [dict(check, scene=1)], [dict(check, sources=[True])]):
            with self.assertRaises(RejectedOutput):
                evaluate(checks)
        self.assertTrue(evaluate([dict(check, sources=[1])]))
        self.assertTrue(evaluate([dict(check, sources=[], status="no_claim")]))
        scenes[0]["overlay_text"] = "13 wells"
        self.assertTrue(evaluate([check]))
        scenes[0].update(evidence_ids=[0, 1], overlay_text="2020: 12 wells.")
        self.assertTrue(evaluate([dict(check, sources=[0, 1])]))
        scenes[0]["overlay_text"] = "2020: 7 wells."
        self.assertEqual(evaluate([dict(check, sources=[0, 1])]), [])

    def test_factual_rewrite_must_pass_new_evidence_check(self):
        from generate_once import _verified_review

        good = dict(scores=dict.fromkeys(editorial_review.CRITERIA, 9), warnings=[], unsupported_claims=[], fixes=[])
        bad = dict(scene=0, sources=[0], status="unsupported", issues=["fabricated cause"])
        fixed = dict(bad, status="supported", issues=[])
        draft = {"scenes": [dict(narration="வறட்சியால் குறைந்தது.")]}
        corrected = {"scenes": [dict(narration="காரணம் தெரியவில்லை.")]}
        revise = Mock(return_value=corrected)
        replies = [good, dict(checks=[bad]), good, dict(checks=[fixed]), dict(safe=True, issues=[])]
        with patch("studio_ai._ollama", side_effect=list(map(json.dumps, replies))) as ask, \
                patch("studio_ai.reserve", return_value=True), patch("studio_ai.health"):
            result, receipt = editorial_review.approve(gemini_engine.GeminiEngine(), "documentary", draft,
                {"evidence": [{"note": "The cause is unknown."}]}, revise, factual=True)
        self.assertEqual(result, corrected)
        self.assertEqual(receipt["scene_citations"], [[0]])
        topic = {"evidence": [{"note": "The cause is unknown."}]}
        self.assertTrue(_verified_review(topic, result, receipt))
        self.assertFalse(_verified_review(topic, result, dict(receipt, scene_citations=[[]])))
        legacy = dict(receipt, digest=editorial_review.fingerprint([topic, result]))
        del legacy["scene_citations"]
        self.assertFalse(_verified_review(topic, result, legacy))
        self.assertIn("fabricated cause", revise.call_args.args[1])
        self.assertEqual([call.args[0] for call in ask.call_args_list], ["editor"]*4 + ["moderation"])

    def test_restore_verified_media_or_stop(self):
        path = self.root / "track.wav"
        path.write_bytes(b"original")
        def recover():
            return campaign.stage("audio", "a", self.fail, lambda _: [path])
        campaign.stage("audio", "a", lambda: "done", lambda _: [path])
        path.write_bytes(b"changed")
        self.assertEqual(recover(), "done")
        self.assertEqual(path.read_bytes(), b"original")
        (self.root / ai.file_digest(path)).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            recover()

    def test_scoring_pause_does_not_shift_timing(self):
        cues = score_cues([SimpleNamespace(visual_shots=[(0, 4), (1, 5)])],
                          [{}, {"beat": "surprise"}], "playful")
        self.assertEqual(sum(t for t, _ in cues), 9)
        self.assertIn((.45, "silence"), cues)

    def test_only_bad_motion_repaired_and_rechecked_before_speech(self):
        motion = dict(set="workbench", move="locked", layers=[
            dict(name="hand", art="hand", poses=[[130, 330, 1, 0], [325, 350, 1, 0]]),
            dict(name="ball", art="E 334455 0 0 43 43", poses=[[300, 340, 1, 0], [260, 420, 1, 0]])])
        scenes = [dict(narration="First", motion=motion), dict(narration="Second", motion={})]
        with patch("studio_ai.generate", return_value=json.dumps(motion)) as ask:
            ai.repair_motion(scenes)
        ask.assert_called_once()
        self.assertIs(scenes[0]["motion"], motion)
        self.assertEqual(scenes[1], dict(narration="Second", motion=motion))
        with patch("studio_ai.generate", return_value="{}") as ask, self.assertRaises(RejectedOutput):
            ai.repair_motion([dict(narration="Bad motion")])
        ask.assert_called_once()

    def test_local_review_receives_real_path_not_script_only(self):
        video = self.root / "film.mp4"
        video.write_bytes(b"test")
        card = json.dumps(dict(scores={k: dict(score=10, observation="0:02") for k in render_review.DIMENSIONS},
                               defects=["misleading image"]))
        captions = video.with_suffix(".ta.srt")
        captions.write_text("words")
        with patch("render_review.check_encoding", return_value=60), patch("render_review.playback_proxies"), \
                patch("render_review.check_scene_motion"), patch("render_review._review_asset") as upload, \
                patch("studio_ai._worker", return_value=card) as worker, self.assertRaises(RejectedOutput):
            render_review.playback_proxies.return_value = {}
            render_review.review_export(video, "short", {}, captions)
        upload.assert_not_called()
        self.assertEqual(worker.call_args.args[1]["video"], str(video.resolve()))

    def test_recovery_timer_does_not_claim_new_day(self):
        with patch.dict(os.environ, STUDIO_RECOVERY="true"), patch.object(delivery, "facts_short") as make:
            self.assertIsNone(studio.prepare({}, daily_cycle.scheduled_time("2026-12-31"), "retry"))
            make.assert_not_called()

    def test_sandbox_cannot_deliver(self):
        with patch.object(delivery, "deliver") as deliver, self.assertRaises(ValueError):
            studio.publish({"approved_manifest": "valid"}, "valid")
        deliver.assert_not_called()

    def test_feedback_needs_comparable_measured_history(self):
        now = daily_cycle.scheduled_time("2026-12-31")
        rows = {str(i): dict(platform="YouTube", content_type="Short", category="Space",
                 media_id=str(i), published=daily_cycle.scheduled_time(f"2026-12-{10+i}").isoformat())
                for i in range(4)}
        with patch.dict(os.environ, DRY_RUN="false"), patch.object(studio.config, "STATE_DIR", self.root), \
                patch("studio_feedback.measure", side_effect=[
                    dict(avg_percentage_viewed=p) for p in (30, 85, 84, 86)]) as ask:
            for _ in range(2):
                studio_feedback.collect({"studio_publications": rows}, now)
            self.assertEqual(ask.call_count, 4)
            self.assertIn("shorter setup", creative_hint("YouTube", "Short", "Space"))
            self.assertEqual(creative_hint("YouTube", "documentary", "Space"), "")

    def test_manual_cloud_trial_only_bypasses_first_sandbox_clock(self):
        now = daily_cycle.scheduled_time("2026-12-31").replace(hour=8)
        with patch.dict(os.environ, STUDIO_MANUAL_TRIAL="true", STUDIO_DEPLOYMENT="cloud"):
            self.assertTrue(daily_cycle.due({}, now))
            self.assertTrue(daily_cycle.due({"preflight_day": "2026-12-31"}, now))
            with patch.dict(os.environ, DRY_RUN="false"):
                self.assertFalse(daily_cycle.due({}, now))

    def test_trial_requires_exact_sandbox_manifest_and_enabled_destinations(self):
        trial = dict(studio_plan=dict(dry="true", destinations=["shorts"]),
                     cycle=dict(production_status="SANDBOX_VALIDATED"), approved_manifest="expected")
        with patch("studio.manifest", return_value="expected") as verify:
            self.assertEqual(studio.verify_trial(trial), "expected")
            with self.assertRaises(ValueError):
                studio.verify_trial(dict(trial, pending={"attempted": True}))
            with patch.dict(os.environ, ENABLE_INSTAGRAM_REELS="true"), self.assertRaises(ValueError):
                studio.verify_trial(trial)
            verify.return_value = "changed"
            with self.assertRaises(ValueError):
                studio.verify_trial(trial)

    def test_freeze_resume_and_tamper_before_publication(self):
        journal = {}
        now = daily_cycle.scheduled_time("2026-12-31")
        def build(day, journal):
            folder = delivery.BUNDLE
            master = folder / "short.mp4"
            master.write_bytes(b"movie")
            sha = ai.file_digest(master)
            for lang in ("ta", "en"):
                (folder / f"short.{lang}.srt").write_text("cues")
            report = dict(status="APPROVED", role="short", sha256=sha, defects=[],
                          scores={k: dict(score=10, observation="1s") for k in render_review.DIMENSIONS})
            (folder / "short.review.json").write_text(json.dumps(report))
            package = dict(video_sha256=sha, recommended_title="fixture", description="fixture", category_id="27",
                           video_tags=[], seo_quality_score=dict.fromkeys(seo_package.CRITERIA, 10))
            seo = folder / "short.seo.json"
            seo.write_text(json.dumps(package))
            sheet = dict(topic="A question", category="Science", FINAL_APPROVED_SCRIPT="A script",
                         FINAL_APPROVED_SCENE_PLAN=[dict(narration="A script", evidence_ids=[0, 1])],
                         QUALITY_SCORECARD=dict.fromkeys(studio.CRITERIA, 9),
                         evidence=[dict(note="facts", sources=[url]) for url in ("https://a.org", "https://b.org")],
                         sources=["https://a.org", "https://b.org"], footage=[dict(source="test", license="own", sha256=sha)])
            (folder / "short-production.json").write_text(json.dumps(sheet))
            return dict(**seo_package.upload_fields("short", package), sha256=sha,
                        seo_sha256=ai.file_digest(seo), sidecars=delivery.release_sidecars("short"))
        with patch.dict(os.environ, DRY_RUN="false"), patch("studio.check_encoding"), patch.object(ai, "preflight") as probe, \
                patch.object(delivery, "validate"), patch("studio.validate_subtitles"), \
                patch.object(delivery, "facts_short", side_effect=build) as generate, \
                patch.object(delivery, "deliver") as send:
            digest = studio.prepare(journal, now, "first")
            restored = delivery.read(delivery.JOURNAL)
            self.assertEqual(studio.prepare(restored, now, "second"), digest)
            probe.assert_called_once()
            generate.assert_called_once()
            studio.publish(restored, digest)
            send.assert_called_once()
            (delivery.BUNDLE / "short.en.srt").write_text("tampered")
            with self.assertRaisesRegex(ValueError, "sidecar"):
                studio.publish(restored, digest)
            send.assert_called_once()
