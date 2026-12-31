"""Offline crash boundaries; no GitHub writes, model traffic or public uploads."""
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from google.genai import types
from pydub import AudioSegment
from pydub.generators import Sine

import campaign
import daily_delivery as delivery
import editorial_benchmark
import fact_short
import first_season
import free_tier
import instagram_reel_engine
import model_routing
import ollama_leads
import pilot_handoff
import production_budget as budget
from automation_runner import _story_script, run_instagram_pipeline
from caption_engine import InvalidTranscript, TranscriptMismatch, transcribe_voice
from daily_state import _cipher
from editorial_review import CRITERIA, approve
from gemini_engine import GeminiEngine, _generate_with_retry
from instagram_story_engine import InstagramStoryEngine
from reference_research import Abstained
from recovery_check import due
from render_review import DIMENSIONS
from resilience import Manager, RejectedOutput, RoutesExhausted, WaitingForProvider
from seo_package import upload_fields
from test_resilience import http
from tts_engine import SentenceAudio, TTSEngine


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, STAGING_CAMPAIGN="true", RESUME_STAGING="false",
            GITHUB_ACTIONS="false", DRY_RUN="true", COST_MODE="ZERO_BUDGET", FREE_TIER_ONLY="true",
            ENABLE_INSTAGRAM_REELS="true", ENABLE_YOUTUBE_SHORTS="true", ENABLE_YOUTUBE_LONG_VIDEO="false",
            GEMINI_API_KEY="fixture", GEMINI_PROJECT_ID="test", GITHUB_SHA="revision",
            STATE_ENCRYPTION_KEY="fixture", QUOTA_STATE_GIT="fixture", AUTOMATION_STATE_GIT="",
            PRODUCTION_FORMAT="instagram", GITHUB_STEP_SUMMARY=str(self.root/"summary"),
            LLM_RECOVERY_HEADROOM="1", TTS_RECOVERY_HEADROOM="1", STAGING_HELD_FORMATS=""))
        self.now = datetime(2026, 12, 18, 11, tzinfo=timezone.utc).timestamp()
        self.enterContext(patch("time.time", side_effect=lambda: self.now))
        self.enterContext(patch.object(model_routing, "STATE_DIR", self.root))
        self.enterContext(patch.object(delivery, "BUNDLE", self.root/"bundle"))
        self.saved = {}
        def save(path, repo=None):
            self.saved[path.name] = _cipher().encrypt(path.read_bytes())
        self.persist = self.enterContext(patch.object(budget, "checkpoint", side_effect=save))
        self.enterContext(patch("daily_state.checkpoint", side_effect=save))
        self.enterContext(patch("campaign.checkpoint", side_effect=save))
        self.enterContext(patch("campaign.download", side_effect=self.download))
        self.enterContext(patch("campaign.subprocess.run", side_effect=self.copy_upload))
        self.observe()
        self.worker(1)

    def copy_upload(self, args, **kwargs):
        self.assertEqual(args[:2], ["node", "scripts/checkpoint.mjs"])
        shutil.copytree(args[2], self.root/args[3])
        return SimpleNamespace(stdout="42")

    def download(self, ref, folder):
        source = self.root/ref["artifact"]
        if not source.exists():
            return False
        shutil.copytree(source, folder, dirs_exist_ok=True)
        return True

    def observe(self, remaining=50):
        self.observation = dict(environment="staging", project_id="test", source="Google AI Studio",
            billing="unbilled", dedicated_project=True, no_paid_overages=True,
            verified_at=datetime.fromtimestamp(self.now, timezone.utc).isoformat(),
            key_sha256=hashlib.sha256(b"fixture").hexdigest(), models={
                m:dict(free=True, rpm=30, rpd=50, remaining=remaining, tpm=250000, max_input_tokens=10000)
                for m in budget.COSTS["shorts"]})
        os.environ["ZERO_BUDGET_SNAPSHOT"] = json.dumps(self.observation)

    def worker(self, number):
        worker = self.root/str(number)
        worker.mkdir()
        model_routing.STATE_DIR = worker
        delivery.BUNDLE = worker/"bundle"
        delivery.BUNDLE.mkdir()
        for name, blob in self.saved.items():
            (worker/name).write_bytes(_cipher().decrypt(blob))
        os.environ.update(GITHUB_RUN_ID=str(number), BUDGET_WORKER_ID=f"worker-{number}",
                          DELIVERY_ARTIFACT=f"release-{number}", FROZEN_ID=str(100+number),
                          RESUME_STAGING=str(number > 1).lower())

    def state(self):
        return json.loads(budget._path().read_text())

    def current(self):
        return campaign.current(self.state(), owner=False)

    def admit(self):
        return budget.action_plan("new", ["shorts", "instagram"])

    def bundle(self, dest):
        role = campaign.ROLES[dest]
        folder = delivery.BUNDLE
        (folder/f"{role}.mp4").write_bytes(f"media-{dest}".encode())
        sha = campaign.file_hash(folder/f"{role}.mp4")
        for lang in ("ta", "en"):
            (folder/f"{role}.{lang}.srt").write_text("fixture")
        report = dict(role=role, status="APPROVED", sha256=sha, defects=[],
                      scores={k:dict(score=10, observation="fixture") for k in DIMENSIONS})
        (folder/f"{role}.review.json").write_text(json.dumps(report))
        package = dict(series={"episode_title":"fixture"}, caption="test", recommended_title="title",
                       video_sha256=sha, description="test", video_tags=["test"], category_id="27")
        seo = folder/f"{role}.seo.json"
        seo.write_text(json.dumps(package))
        (folder/"story-production.json").write_text("{}")
        plan = dict(destinations=self.current()["selected"], errors=[], brand_version=2,
                    render_review_version=1, seo_version=1)
        plan[role] = dict(**upload_fields(role, package), sha256=sha, seo_sha256=campaign.file_hash(seo),
                          sidecars=delivery.release_sidecars(role))
        (folder/"plan.json").write_text(json.dumps(plan))
        budget.finish(dest, "APPROVED")
        shutil.copytree(folder, self.root/os.environ["DELIVERY_ARTIFACT"])
        campaign.freeze()

    def finalize(self):
        with patch.object(delivery, "validate"), patch.object(delivery, "validate_subtitles"):
            return campaign.finalize()

    def test_no_sibling_generation_after_terminal_speech_failure(self):
        self.admit()
        plan = {"day": "2026-12-30", "errors": []}
        with patch("daily_delivery.story", side_effect=TranscriptMismatch("changed dialogue")), \
                patch("daily_delivery.facts_short") as short:
            delivery._brand_assets(plan, ["instagram", "shorts"])
        short.assert_not_called()
        final = self.finalize()
        self.assertEqual(final["state"], "FAILED_PERMANENT")
        self.assertEqual(final["deferred"]["shorts"]["reason"], "terminal_campaign_failure")
        self.assertNotIn("shorts", final["failures"])
        self.assertFalse(self.state()["used"])

    def test_transient_story_outage_still_allows_independent_short(self):
        self.admit()
        plan = {"day": "2026-12-30", "errors": []}
        with patch("daily_delivery.story", side_effect=WaitingForProvider("offline")), \
                patch("daily_delivery.facts_short", side_effect=WaitingForProvider("held")) as short:
            delivery._brand_assets(plan, ["instagram", "shorts"])
        short.assert_called_once()
        self.assertEqual(self.finalize()["state"], "WAITING_FOR_PROVIDER")

    def test_503_short_survives_restart_final_proof_and_production_gate(self):
        self.assertEqual(set(self.admit()), {"instagram", "shorts"})
        reservation = self.current()["reservation_id"]
        campaign.stage("story_bible", {}, lambda: {"name":"original"})
        def outage(_):
            budget.charge(budget.CREATIVE, 100)
            raise http(503, {"Retry-After":"901"})
        with self.assertRaises(RoutesExhausted):
            campaign.stage("script", {}, lambda: Manager(clock=lambda: self.now).run(
                "text", [budget.CREATIVE], budget.CREATIVE, outage), model=budget.CREATIVE)
        budget.finish("instagram", "WAITING_FOR_PROVIDER")
        self.bundle("shorts")
        first = self.finalize()
        self.assertEqual(campaign.summary(first)[0], "STAGING PARTIAL")
        self.assertFalse(due(self.state(), self.observation, "revision", "test", self.now))
        self.assertNotIn("staging-validation.json", self.saved)
        self.now += 902
        self.assertTrue(due(self.state(), self.observation, "revision", "test", self.now))
        self.worker(2)
        self.assertEqual(self.admit(), ["instagram"])
        self.assertEqual(self.current()["reservation_id"], reservation)
        self.assertEqual(self.state()["jobs"]["worker-2:instagram"]["allocated"][budget.CREATIVE], 6)
        self.assertEqual(campaign.stage("story_bible", {}, self.fail), {"name":"original"})
        self.assertEqual(campaign.stage("script", {}, lambda: Manager(clock=lambda: self.now).run(
            "text", [budget.CREATIVE], budget.CREATIVE, lambda _: "recovered")), "recovered")
        self.bundle("instagram")
        complete = self.finalize()
        self.assertEqual(campaign.summary(complete)[0], "STAGING COMPLETE")
        self.assertEqual(complete["approved"]["shorts"], first["approved"]["shorts"])
        self.assertEqual(set(json.loads(_cipher().decrypt(self.saved["staging-validation.json"]))["hashes"]),
                         {"short", "vertical"})
        with patch.dict(os.environ, DRY_RUN="false", ENABLE_VALIDATED_PRODUCTION="true",
                        ENABLE_AUTONOMOUS_PUBLISHING="true", AUTHORIZED_STAGING_PROOF="unapproved"):
            with self.assertRaises(budget.BudgetHold):
                campaign.authorized()
            production = dict(self.observation, project_id="production", environment="production",
                              key_sha256=hashlib.sha256(b"separate").hexdigest())
            os.environ.update(GEMINI_PROJECT_ID="production", GEMINI_API_KEY="separate",
                              ZERO_BUDGET_SNAPSHOT=json.dumps(production))
            with self.assertRaises(budget.BudgetHold):
                campaign.authorized()
            os.environ["AUTHORIZED_STAGING_PROOF"] = complete["proof"]
            journal = {"cycle":{"cycle_id":"paired", "destinations":["shorts","instagram"]}}
            target = self.root/"production"
            with patch.object(delivery, "validate"), patch.object(delivery, "validate_subtitles"):
                campaign.promote(journal, "2026-12-18", ["shorts", "instagram"], target)
            self.assertEqual((target/"short.mp4").read_bytes(), b"media-shorts")
            self.assertEqual((target/"vertical.mp4").read_bytes(), b"media-instagram")
            journal["pending"] = {"receipts":{"shorts":{"status":"uploading"}}}
            with patch.object(delivery, "BUNDLE", target), patch.object(delivery, "YouTubeUploader") as uploader, \
                    self.assertRaises(budget.BudgetHold):
                delivery.deliver(delivery.read(target/"plan.json"), journal, "test", "3", ["shorts","instagram"])
            uploader.assert_not_called()
            journal.pop("pending")
            journal["campaign_releases"][complete["id"]]["receipts"]["shorts"] = {"id":"confirmed"}
            with self.assertRaises(budget.BudgetHold):
                campaign.check_remaining(journal, ["shorts", "instagram"])
            marker = model_routing.STATE_DIR/"staging-validation.json"
            marker.write_text(json.dumps(dict(delivery.read(marker), hashes={"short":"tampered"})))
            with self.assertRaises(budget.BudgetHold):
                campaign.authorized()

    def test_unconfirmed_upload_never_marks_stage_complete(self):
        self.admit()
        audio = self.root/"clip"
        audio.write_bytes(b"audio")
        with patch.object(campaign, "upload", side_effect=campaign.TransferHold()), \
                self.assertRaises(campaign.TransferHold):
            campaign.stage("narration", "test", lambda: "raw", lambda _: [audio])
        entry = next(iter(self.current()["stages"].values()))
        self.assertEqual(entry["status"], "WAITING_FOR_PROVIDER")
        self.assertNotIn("artifact", entry)

    def test_recovery_after_freeze_verifies_without_new_admission(self):
        self.admit()
        self.bundle("shorts")
        self.now += campaign.LEASE + 1
        self.worker(2)
        self.assertEqual(self.admit(), ["instagram"])
        self.bundle("instagram")
        self.now += campaign.LEASE + 1
        self.worker(3)
        self.assertEqual(self.admit(), [])
        self.assertEqual(self.finalize()["state"], "STAGING_COMPLETE")

    def test_tampered_media_never_unlocks_production(self):
        self.admit()
        self.bundle("instagram")
        (self.root/"release-1"/"vertical.mp4").write_bytes(b"tampered")
        self.assertNotIn("instagram", self.finalize()["approved"])
        self.assertNotIn("staging-validation.json", self.saved)

    def test_pilot_handoff_requires_review_and_cannot_override_editorial_veto(self):
        revision = "a"*40
        draft = dict(model="local:8b", digest="b"*64, release_eligible=False, scenes=[
            dict(scene_number=i, narration=s["narration"], proposed_direction=f"Action {i}")
            for i, s in enumerate(first_season.pilot()["scenes"], 1)])
        raw = json.dumps(draft)
        pin, directions = pilot_handoff.inspect_draft(raw, revision)
        with patch.dict(os.environ, GITHUB_SHA=revision, STAGING_PILOT_DRAFT=raw,
                        REVIEWED_PILOT_SHA256=pin, GEMINI_TTS_MODEL=budget.VOICE):
            for change in (dict(DRY_RUN="false"), dict(GITHUB_SHA="b"*40),
                           dict(REVIEWED_PILOT_SHA256=""), dict(STAGING_PILOT_DRAFT=""),
                           dict(STAGING_PILOT_DRAFT=raw.replace("Action 1", "changed"))):
                with self.subTest(change=list(change)), patch.dict(os.environ, change), self.assertRaises(ValueError):
                    pilot_handoff.reviewed_directions()
            self.admit()
            engine = InstagramStoryEngine.__new__(InstagramStoryEngine)
            engine.state_file = self.root / "series.json"
            state = dict(first_season.outline(), series_id="third-bell-s1", next_part_index=0, published=[])
            with patch("automation_runner.InstagramStoryEngine", return_value=engine), \
                    patch.object(engine, "ensure_active_series", return_value=state), \
                    patch("automation_runner.review_vertical", side_effect=RejectedOutput("veto")) as review, \
                    patch("automation_runner.render_instagram_reel") as render:
                result = run_instagram_pipeline(skip_upload=True)
            self.assertTrue(result["rejected"])
            self.assertEqual([s["camera"] for s in review.call_args.args[1]["scenes"]], directions)
            render.assert_not_called()
            self.assertFalse(self.current()["approved"])
            self.now += campaign.LEASE + 1
            self.worker(2)
            with patch.dict(os.environ, REVIEWED_PILOT_SHA256="c"*64), self.assertRaises(budget.BudgetHold):
                self.admit()

    def test_pilot_handoff_rejects_changed_copy_order_and_release_fields(self):
        scenes = [dict(scene_number=i, narration=s["narration"], proposed_direction=f"Action {i}")
                  for i, s in enumerate(first_season.pilot()["scenes"], 1)]
        draft = dict(model="trial:4b", digest="c"*64, release_eligible=False, scenes=scenes)
        for change in (dict(scenes=scenes[::-1]), dict(release_eligible=True), dict(status="APPROVED"),
                       dict(scenes=[dict(scenes[0], narration="altered"), *scenes[1:]]),
                       dict(scenes=[dict(scenes[0], proposed_direction="Action 2"), *scenes[1:]])):
            with self.assertRaises(ValueError):
                pilot_handoff.inspect_draft(json.dumps({**draft, **change}), "a"*40)

    def test_new_campaign_uses_current_pilot_and_resume_uses_its_checkpoint(self):
        self.admit()
        engine = InstagramStoryEngine.__new__(InstagramStoryEngine)
        engine.state_file = self.root / "series.json"
        old = dict(first_season.pilot(), series_id="third-bell-s1")
        old["scenes"][0]["narration"] = "மீனா fuse-ஐக் கழட்டி மாமா கையில வச்சா."
        state = dict(first_season.outline(), series_id=old["series_id"], next_part_index=0,
                     pending_episode=old, published=[], casting={"voice": "Sulafat", "model": budget.VOICE})
        with patch.dict(os.environ, GEMINI_TTS_MODEL=budget.VOICE, INSTAGRAM_GEMINI_TTS_VOICE="auto"):
            episode = _story_script(engine, state)
        self.assertEqual(episode["scenes"], first_season.pilot()["scenes"])
        self.assertEqual(episode["casting"], {"voice": "Charon", "model": budget.VOICE})
        self.assertEqual(state["casting"]["voice"], "Sulafat")
        self.assertIs(state["pending_episode"], old)
        self.assertEqual(state["next_part_index"], 0)
        self.now += campaign.LEASE + 1
        self.worker(2)
        self.admit()
        with patch.object(engine, "expand_next_part", side_effect=AssertionError("checkpoint not restored")):
            self.assertEqual(_story_script(engine, state), episode)
        with self.assertRaisesRegex(RejectedOutput, "cursor"):
            _story_script(engine, dict(state, published=[{"part_number": 1}]))

    def test_production_and_later_staging_parts_preserve_pending_copy(self):
        self.admit()
        engine = InstagramStoryEngine.__new__(InstagramStoryEngine)
        for dry, number, series in (("false", 1, "third-bell-s1"), ("true", 2, "third-bell-s1"),
                                    ("true", 1, "other")):
            pending = dict(series_id=series, part_number=number, scenes=[{"narration": "pending"}])
            state = dict(first_season.outline(), series_id=series, next_part_index=number-1,
                         pending_episode=pending)
            with self.subTest(dry=dry, number=number, series=series), patch.dict(os.environ, DRY_RUN=dry), \
                    patch.object(engine, "save_state") as save:
                self.assertEqual(_story_script(engine, state)["scenes"], pending["scenes"])
                save.assert_not_called()

    def test_changed_or_missing_approval_blocks_staging_before_media(self):
        episode = dict(first_season.pilot(), series_id="third-bell-s1")
        with patch("instagram_reel_engine.campaign.stage") as stage:
            for script in ("", "different narration"):
                episode["FINAL_APPROVED_SCRIPT"] = script
                for purpose in ("story", "facts"):
                    with self.subTest(purpose=purpose), self.assertRaisesRegex(RejectedOutput, "editorial approval"):
                        instagram_reel_engine._render(episode, "test", purpose)
            stage.assert_not_called()

    def test_too_short_caption_draft_is_not_replayed_after_resume(self):
        self.admit()
        text = "மீனா மணி சத்தம் கேட்டதும் இருட்டில் திரும்பி ரவி மாமாவைப் பார்த்தாள்"
        path = self.root / "take.wav"
        path.write_bytes(b"fixture")
        sa = SentenceAudio(text, path, 3, 0, "Story", take_inputs=(text, "Story"))
        bad = json.dumps([dict(start=0, end=.15, text=text, en="Too fast")])
        good = json.dumps([dict(start=0, end=1, text=" ".join(text.split()[:4]), en="Meena heard the bell"),
                           dict(start=1, end=3, text=" ".join(text.split()[4:]), en="and turned to Ravi")])
        pcm = SimpleNamespace(stdout=b"ab"*72000, stderr=b"")
        with patch("caption_engine.subprocess.run", return_value=pcm), \
                patch.dict(os.environ, TAMIL_ASR_MODEL_DIR=""), \
                patch("caption_engine._generate_with_retry", side_effect=[bad, bad, good]) as ask:
            with self.assertRaises(WaitingForProvider):
                transcribe_voice([sa], engine=Mock())
            self.now += campaign.LEASE + 1
            self.worker(2)
            self.admit()
            transcribe_voice([sa], engine=Mock())
            self.assertEqual(ask.call_count, 3)
            self.assertEqual(sa.spoken_cues, json.loads(good))

    def test_staging_story_rechecks_uncut_audio_before_spending_voice(self):
        self.admit()
        text = "மீனா வரவில்லை"
        path = self.root / "take.wav"
        sa = SentenceAudio(text, path, 1, 0, "Story", take_inputs=(text, "Story"))
        def cue(line):
            return json.dumps([dict(start=0, end=1, text=line, en="She did not come")])
        repair = Mock()
        pcm = Sine(400, sample_rate=24000).to_audio_segment(duration=1000)
        with pcm.export(path, format="wav"), \
                patch("caption_engine.subprocess.run", return_value=SimpleNamespace(stdout=pcm.raw_data, stderr=b"")), \
                patch.dict(os.environ, TAMIL_ASR_MODEL_DIR=""), \
                patch("caption_engine._generate_with_retry", side_effect=[cue("மீனாவரவில்லை"), cue(text)]) as ask:
            transcribe_voice([sa], engine=Mock(), repair=repair)
            transcribe_voice([sa], engine=Mock(), repair=repair)
        self.assertEqual(ask.call_count, 2)
        self.assertNotIn(text, ask.call_args.args[2][0])
        self.assertEqual(sa.spoken_cues[0]["text"], text)
        repair.assert_not_called()

    def test_uncut_real_word_change_cannot_use_spacing_retry(self):
        self.admit()
        path = self.root / "take.wav"
        sa = SentenceAudio("மீனா வரவில்லை", path, 1, 0, "Story", take_inputs=("script", "Story"))
        pcm = Sine(400, sample_rate=24000).to_audio_segment(duration=1000)
        wrong = json.dumps([dict(start=0, end=1, text="மீனா வந்தாள்", en="She came")])
        with pcm.export(path, format="wav"), \
                patch("caption_engine.subprocess.run", return_value=SimpleNamespace(stdout=pcm.raw_data, stderr=b"")), \
                patch("caption_engine._generate_with_retry", return_value=wrong) as ask, \
                self.assertRaises(TranscriptMismatch):
            campaign.stage("narration", sa.take_inputs, lambda: "cached")
            transcribe_voice([sa], engine=Mock())
        ask.assert_called_once()

    def test_verified_pickup_checkpoint_is_bound_to_replacement_audio(self):
        self.admit()
        path = self.root / "take.wav"
        text = "மீனா வைத்தாள்"
        inputs = (text, "Story", "Sulafat", "story")
        sa = SentenceAudio(text, path, 2, 0, "Story", take_inputs=inputs)
        path.write_bytes(b"original")
        campaign.stage("narration", inputs, lambda: "original", lambda _: [path])
        def repair(track):
            path.write_bytes(b"replacement")
            campaign.stage("pickup", inputs, lambda: "replacement", lambda _: [path])
            track.pickup = True
        def recognize(track, *_):
            if not track.pickup:
                raise TranscriptMismatch("wrong", "மீனா வைத்தான்")
            track.spoken_cues = [dict(start=0, end=1, text=text, en="Meena placed it")]
        with patch.dict(os.environ, TAMIL_ASR_MODEL_DIR=""), \
                patch("caption_engine._transcribe_one", side_effect=recognize) as calls:
            transcribe_voice([sa], engine=Mock(), repair=repair)
            self.assertEqual(calls.call_count, 2)
            self.now += campaign.LEASE + 1
            self.worker(2)
            self.admit()
            sa.spoken_cues = ()
            transcribe_voice([sa], engine=Mock())
            self.assertEqual(calls.call_count, 2)
            self.assertEqual(sa.spoken_cues[0]["text"], text)
            path.write_bytes(b"another recording")
            transcribe_voice([sa], engine=Mock())
            self.assertEqual(calls.call_count, 3)

    def test_retry_only_unfinished_audio_then_only_translation_after_outages(self):
        self.admit()
        path = self.root / "stem.wav"
        path.write_bytes(b"fixture")
        text = "மீனா கயிற்றை இழுத்தாள்"
        sa = SentenceAudio(text, path, 10, 3, "Story", take_inputs=(text, "Story"))
        first = json.dumps([dict(start=.1, end=9.8, text="மீரா கயிற்றை இழுத்தான்", en="Wrong")])
        left = json.dumps([dict(start=.2, end=4.9, text="மீனா", en="Meena")])
        right = json.dumps([dict(start=.2, end=4.9, text="கயிற்றை இழுத்தாள்", en="தமிழ்")])
        responses = [first, left, WaitingForProvider("span"), right, WaitingForProvider("translation"),
                     json.dumps([dict(id=0, text="pulled the rope")])]
        pcm = SimpleNamespace(stdout=b"ab"*240000, stderr=b"")
        with patch("caption_engine.subprocess.run", return_value=pcm), \
                patch("caption_engine.detect_silence", return_value=[[4800, 5200]]), \
                patch.dict(os.environ, TAMIL_ASR_MODEL_DIR=""), \
                patch("caption_engine._generate_with_retry", side_effect=responses) as calls:
            for worker in (2, 3):
                with self.assertRaises(WaitingForProvider):
                    transcribe_voice([sa], engine=Mock())
                self.assertFalse(sa.spoken_cues)
                self.assertEqual(self.current()["failures"]["instagram"]["status"], "WAITING_FOR_PROVIDER")
                self.now += campaign.LEASE + 1
                self.worker(worker)
                self.admit()
            transcribe_voice([sa], engine=Mock())
        self.assertEqual([c.kwargs["route_kind"] for c in calls.call_args_list],
                         ["spoken_captions"] * 4 + ["captions"] * 2)
        self.assertEqual(sa.spoken_cues[-1]["en"], "pulled the rope")
        self.assertEqual(sa.spoken_cues[-1]["start"], 5.2)

    def reviewed_benchmark(self):
        report = editorial_benchmark.template()
        for name, pair in report["cases"].items():
            pair.update(judge_note="Offline fixture: checked handoff and lunar rotation", accepted=True)
            for model in (budget.CREATIVE, budget.STRUCTURED):
                card = dict(scores=dict.fromkeys(CRITERIA, 9), fixes=[], unsupported_claims=[], warnings=[])
                if name == "broken_handoff":
                    card["scores"]["scene_continuity"] = 3
                    card["fixes"] = ["Restore the knot"]
                if name == "false_moon":
                    card["scores"]["factual_accuracy"] = 2
                    card["fixes"] = ["Correct the rotation"]
                    card["unsupported_claims"] = ["Moon never turns"]
                pair[model] = card
        os.environ["REVIEWED_EDITORIAL_BENCHMARK"] = json.dumps(report)
        return report

    def test_vertical_scorecard_switches_once_and_reuses_validated_checkpoint(self):
        report = self.reviewed_benchmark()
        self.admit()
        engine = Mock(model_name=budget.CREATIVE, fallback_models=[])
        send = engine.client.models.generate_content
        send.side_effect = [http(503), Mock(text=json.dumps(report["cases"]["pilot"][budget.STRUCTURED]))]
        manager = Manager(clock=lambda: self.now, sleep=Mock())
        with patch("gemini_engine.Manager", return_value=manager):
            for _ in range(2):
                _, receipt = approve(engine, "serialized fiction", {"script": "draft"}, {},
                                     self.fail, factual=False, vertical=True)
                self.assertEqual(receipt["status"], "APPROVED")
        manager.sleep.assert_not_called()
        self.assertEqual([c.kwargs["model"] for c in send.call_args_list], [budget.CREATIVE, budget.STRUCTURED])
        self.assertEqual(send.call_args_list[0].kwargs["config"], send.call_args_list[1].kwargs["config"])
        self.assertEqual(self.state()["used"], {budget.CREATIVE: 1, budget.STRUCTURED: 1})
        self.assertEqual(campaign.summary(self.current())[1]["editorial_attempts"], [
            dict(format="instagram", models=[budget.CREATIVE, budget.STRUCTURED], status="COMPLETE")])
        self.assertGreater(manager.overload_until("text/" + budget.CREATIVE), self.now)
        self.assertEqual(free_tier.routes("text", budget.CREATIVE, [budget.STRUCTURED]), [budget.CREATIVE])

    def test_invalid_comparison_or_missing_lite_budget_keeps_flash_only(self):
        report = self.reviewed_benchmark()
        self.admit()
        def routes():
            return free_tier.routes("vertical_scorecard", budget.CREATIVE, [])
        self.assertEqual(routes(), [budget.CREATIVE, budget.STRUCTURED])
        for name, change in [("pilot", {"accepted": False}), ("false_moon", {
                budget.STRUCTURED: report["cases"]["moon"][budget.STRUCTURED]})]:
            with patch.dict(report["cases"][name], change), patch.dict(
                    os.environ, REVIEWED_EDITORIAL_BENCHMARK=json.dumps(report)):
                self.assertEqual(routes(), [budget.CREATIVE])
        with patch.dict(os.environ, DRY_RUN="false"):
            self.assertEqual(routes(), [budget.CREATIVE])
        with budget.ledger() as state:
            state["jobs"]["worker-1:instagram"]["reserved"][budget.STRUCTURED] = 3
        self.assertEqual(routes(), [budget.CREATIVE])

    def test_held_flash_short_uses_qualified_reviewer_but_never_ignores_its_veto(self):
        report = self.reviewed_benchmark()
        self.admit()
        os.environ["PRODUCTION_FORMAT"] = "shorts"
        manager = Manager(clock=lambda: self.now, sleep=Mock())
        with manager.transaction() as state:
            manager.entry(state, "text/" + budget.CREATIVE).update(
                circuit="OPEN", reason="transient", next_attempt=self.now + 450)
        engine = Mock(model_name=budget.CREATIVE, fallback_models=[])
        send = engine.client.models.generate_content
        send.return_value.text = json.dumps(report["cases"]["false_moon"][budget.STRUCTURED])
        revise = Mock(side_effect=RejectedOutput("unsupported claim"))
        with patch("gemini_engine.Manager", return_value=manager), self.assertRaisesRegex(
                RejectedOutput, "unsupported claim"):
            approve(engine, "facts Short", {"script": "fixture"}, {"evidence": ["rotation"]},
                    revise, factual=True, vertical=True)
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["model"], budget.STRUCTURED)
        self.assertEqual(self.state()["used"], {budget.STRUCTURED: 1})
        manager.sleep.assert_not_called()

    def test_qualified_alternate_respects_operator_disable(self):
        self.reviewed_benchmark()
        self.admit()
        manager = Manager(clock=lambda: self.now, sleep=Mock())
        with manager.transaction() as state:
            manager.entry(state, "text/" + budget.CREATIVE).update(enabled=False)
        engine = Mock(model_name=budget.CREATIVE, fallback_models=[])
        with patch("gemini_engine.Manager", return_value=manager), self.assertRaises(RoutesExhausted):
            approve(engine, "serialized fiction", {"script": "fixture"}, {}, self.fail,
                    factual=False, vertical=True)
        engine.client.models.generate_content.assert_not_called()
        self.assertFalse(self.state()["used"])

    def test_benchmark_does_not_override_flash_veto_or_quota_hold(self):
        report = self.reviewed_benchmark()
        self.admit()
        engine = Mock(model_name=budget.CREATIVE, fallback_models=[])
        send = engine.client.models.generate_content
        send.side_effect = [Mock(text=json.dumps(report["cases"]["broken_handoff"][budget.CREATIVE])), http(429)]
        revise = Mock(side_effect=RejectedOutput("veto"))
        for error in (RejectedOutput, budget.BudgetHold):
            with self.assertRaises(error):
                approve(engine, "serialized fiction", {"script": error.__name__}, {}, revise, factual=False, vertical=True)
        revise.assert_called_once()
        self.assertEqual([c.kwargs["model"] for c in send.call_args_list], [budget.CREATIVE]*2)

    def test_staging_text_503_limits_shared_route_without_spending_sibling_reservation(self):
        self.admit()
        client = Mock()
        client.models.generate_content.side_effect = [http(503), Mock(text="recovered")]
        client.models.generate_content_stream.side_effect = http(503)
        manager = Manager(clock=lambda: self.now, sleep=lambda delay: setattr(self, "now", self.now + delay))
        with patch("gemini_engine.Manager", return_value=manager):
            for dest in ("instagram", "shorts"):
                os.environ["PRODUCTION_FORMAT"] = dest
                with self.assertRaises(RoutesExhausted):
                    _generate_with_retry(client, budget.CREATIVE, "fixture")
            client.models.generate_content.assert_called_once()
            client.models.generate_content_stream.assert_called_once()
            jobs = self.state()["jobs"]
            self.assertEqual(jobs["worker-1:instagram"]["used"][budget.CREATIVE], 2)
            self.assertEqual(jobs["worker-1:shorts"]["used"], {})
            self.now += 370
            self.assertEqual(_generate_with_retry(client, budget.CREATIVE, "fixture"), "recovered")

    def test_flash_504_resumes_only_unfinished_work_after_bounded_hold(self):
        self.admit()
        os.environ["PRODUCTION_FORMAT"] = "shorts"
        key = "text/" + budget.CREATIVE
        manager = Manager(clock=lambda: self.now, sleep=lambda delay: setattr(self, "now", self.now + delay))
        with manager.transaction() as state:
            manager.entry(state, key).update(circuit="OPEN", trips=6, next_attempt=self.now)
        client = Mock()
        send = client.models.generate_content
        send.side_effect = [http(504), Mock(text="script")]
        stream = client.models.generate_content_stream
        stream.side_effect = http(504)
        def write():
            return _generate_with_retry(client, budget.CREATIVE, "brief")
        campaign.stage("research", "topic", lambda: "saved evidence", model=budget.STRUCTURED)
        with patch("gemini_engine.Manager", return_value=manager), self.assertRaises(RoutesExhausted):
            campaign.stage("script_candidate", "brief", write, model=budget.CREATIVE)
        send.assert_called_once()
        stream.assert_called_once()
        for call in (send.call_args, stream.call_args):
            self.assertEqual(call.kwargs["config"]["http_options"],
                             {"timeout": 300_000, "retry_options": {"attempts": 1}})
        self.assertEqual(self.state()["jobs"]["worker-1:instagram"]["used"], {})
        retry = self.finalize()["next_retry_at"]
        self.assertTrue(480 <= retry - self.now <= 576)
        self.now = retry + 1
        self.worker(2)
        self.assertIn("shorts", self.admit())
        self.assertEqual(campaign.stage("research", "topic", self.fail, model=budget.STRUCTURED), "saved evidence")
        with patch("gemini_engine.Manager", return_value=Manager(clock=lambda: self.now)):
            self.assertEqual(campaign.stage("script_candidate", "brief", write, model=budget.CREATIVE), "script")
        self.assertEqual(self.state()["used"][budget.CREATIVE], 3)

    def test_flash_transient_holds_include_transport_timeouts_and_creative_reviews(self):
        self.admit()
        manager = Manager(clock=lambda: self.now, sleep=Mock())
        key = "seo_review/" + budget.CREATIVE
        for error in [http(408), http(500), http(502), http(503), http(504), TimeoutError()]:
            with self.subTest(error=error):
                with manager.transaction() as state:
                    manager.entry(state, key).update(circuit="OPEN", trips=8, next_attempt=self.now)
                with self.assertRaises(RoutesExhausted):
                    manager.run("seo_review", [budget.CREATIVE], budget.CREATIVE, Mock(side_effect=error), attempts=1)
                self.assertTrue(480 <= manager.overload_until(key) - self.now <= 576)
        manager.sleep.assert_not_called()

    def test_flash_retry_does_not_outlive_job_lease(self):
        self.admit()
        with budget.ledger() as state:
            state["jobs"]["worker-1:instagram"]["lease_until"] = self.now + 360
        manager = Manager(clock=lambda: self.now, sleep=Mock())
        client = Mock()
        client.models.generate_content.side_effect = TimeoutError()
        with patch("gemini_engine.Manager", return_value=manager), self.assertRaises(RoutesExhausted):
            _generate_with_retry(client, budget.CREATIVE, "brief")
        manager.sleep.assert_not_called()
        client.models.generate_content.assert_called_once()

    def test_half_open_503_defers_instead_of_spending_another_flash_ticket(self):
        self.admit()
        manager = Manager(clock=lambda: self.now, sleep=Mock())
        key = "text/" + budget.CREATIVE
        with manager.transaction() as state:
            manager.entry(state, key).update(circuit="OPEN", trips=6, next_attempt=self.now)
        client = Mock()
        client.models.generate_content.side_effect = http(503)
        with patch("gemini_engine.Manager", return_value=manager), self.assertRaises(RoutesExhausted):
            _generate_with_retry(client, budget.CREATIVE, "fixture")
        client.models.generate_content_stream.assert_not_called()
        manager.sleep.assert_not_called()
        self.assertGreater(manager.overload_until(key), self.now)
        self.assertEqual(self.state()["used"], {budget.CREATIVE: 1})

    def test_tts_outage_preserves_remaining_chapter_and_pickup_quota(self):
        self.admit()
        with patch("natural_speech.GEMINI_API_KEY", "fixture"), patch("natural_speech.genai.Client") as client:
            engine = TTSEngine(output_dir=self.root, purpose="story", expressive_voice="Charon", provider="gemini")
            send = client.return_value.interactions.create
            send.side_effect = http(503)
            with self.assertRaises(RoutesExhausted):
                engine._narrator.synthesize("மணி சத்தம் கேட்டது", self.root / "clip.wav", "Story")
        send.assert_called_once()
        self.assertEqual(self.state()["used"], {budget.VOICE: 1})

    def test_recurring_flash_timeout_recovers_inside_one_worker(self):
        self.admit()
        key = "text/" + budget.CREATIVE
        def wait(delay):
            self.assertTrue(480 <= delay <= 576)
            self.assertIsNone(manager.admit(key, True))
            self.assertEqual(self.state()["used"][budget.CREATIVE], 1)
            self.now += delay
        manager = Manager(clock=lambda: self.now, sleep=wait)
        with manager.transaction() as state:
            manager.entry(state, key).update(circuit="OPEN", trips=6, next_attempt=self.now)
        client = Mock()
        client.models.generate_content.side_effect = http(504)
        client.models.generate_content_stream.return_value = (types.GenerateContentResponse(
            candidates=[types.Candidate(content=types.Content(parts=[types.Part(text=text)]),
                                         finish_reason=reason)]) for text, reason in [("recov", None), ("ered", "STOP")])
        validate = Mock()
        schema = {"type": "STRING"}
        with patch("gemini_engine.Manager", return_value=manager):
            self.assertEqual(_generate_with_retry(client, budget.CREATIVE, "fixture",
                             response_schema=schema, validate_response=validate), "recovered")
        validate.assert_called_once_with("recovered")
        retry = client.models.generate_content_stream.call_args.kwargs
        self.assertEqual(retry["model"], budget.CREATIVE)
        self.assertEqual(retry["config"]["response_schema"], schema)
        self.assertEqual(retry["config"]["thinking_config"]["thinking_level"], "LOW")
        self.assertEqual(self.current()["attempts"], 1)
        self.assertEqual(self.state()["used"][budget.CREATIVE], 2)
        with manager.transaction() as state:
            self.assertEqual(state["providers"][key]["circuit"], "HALF_OPEN")

    def test_partial_flash_stream_never_reaches_validator(self):
        self.admit()
        manager = Manager(clock=lambda: self.now, sleep=Mock())
        client = Mock()
        client.models.generate_content.side_effect = http(504)
        client.models.generate_content_stream.return_value = (types.GenerateContentResponse(
            candidates=[types.Candidate(content=types.Content(parts=[types.Part(text="{}")]))]) for _ in range(1))
        validate = Mock()
        with patch("gemini_engine.Manager", return_value=manager), self.assertRaises(RoutesExhausted) as error:
            _generate_with_retry(client, budget.CREATIVE, "brief", validate_response=validate)
        self.assertTrue(error.exception.transient)
        validate.assert_not_called()
        self.assertEqual(self.state()["used"][budget.CREATIVE], 2)

    def test_flash_reprobe_respects_provider_policy_and_reservation(self):
        self.admit()
        key = "text/" + budget.CREATIVE
        manager = Manager(clock=lambda: self.now, sleep=Mock())
        for policy, retry_after, remaining in [({}, 3600, 5), ({"cooldown": 900}, 0, 4),
                                                ({"attempts": 1}, 0, 3), ({}, 0, 1)]:
            with manager.transaction() as state:
                manager.entry(state, key).update(circuit="OPEN", trips=0, next_attempt=self.now, policy=policy)
            with budget.ledger() as state:
                state["jobs"]["worker-1:instagram"]["reserved"][budget.CREATIVE] = remaining
            client = Mock()
            client.models.generate_content.side_effect = http(503, {"Retry-After": str(retry_after)})
            with patch("gemini_engine.Manager", return_value=manager), self.assertRaises(RoutesExhausted):
                _generate_with_retry(client, budget.CREATIVE, "fixture")
            client.models.generate_content.assert_called_once()
            manager.sleep.assert_not_called()
            self.assertGreaterEqual(manager.overload_until(key), self.now + max(retry_after, policy.get("cooldown", 300)))

    def test_single_format_admission_explains_missing_short_without_spending(self):
        self.observe()
        self.observation["models"][budget.CREATIVE]["remaining"] = 16
        with patch.dict(os.environ, ZERO_BUDGET_SNAPSHOT=json.dumps(self.observation)), \
                patch("production_budget.record") as report:
            self.assertEqual(self.admit(), ["instagram"])
        report.assert_called_once()
        self.assertEqual(report.call_args.args, ("FORMAT_DEFERRED",))
        detail = report.call_args.kwargs
        self.assertEqual((detail["destination"], detail["reason"]), ("shorts", "insufficient_quota"))
        self.assertEqual(detail["available"][budget.CREATIVE], 8)
        self.assertEqual(detail["required"][budget.CREATIVE], 9)
        self.assertEqual(campaign.summary(self.current())[1]["deferred"]["shorts"]["reason"], "insufficient_quota")
        self.assertFalse(self.state()["used"])

    @patch.dict(os.environ, ENABLE_OLLAMA_SHORT_LEADS="true")
    def test_local_discovery_allows_short_with_seven_flash_without_spending_headroom(self):
        self.observe()
        self.observation["models"][budget.CREATIVE]["remaining"] = 15
        with patch.dict(os.environ, ZERO_BUDGET_SNAPSHOT=json.dumps(self.observation)):
            self.assertEqual(self.admit(), ["instagram", "shorts"])
        jobs = self.state()["jobs"]
        self.assertEqual(jobs["worker-1:shorts"]["reserved"][budget.CREATIVE], 7)
        self.assertEqual(jobs["worker-1:instagram"]["reserved"][budget.CREATIVE], 7)
        self.assertFalse(self.state()["used"])

    def test_speech_not_debited_when_final_reviews_would_be_impossible(self):
        self.admit()
        for _ in range(6):
            budget.charge(budget.CREATIVE, 100)
        with self.assertRaisesRegex(budget.BudgetHold, "AV and SEO"):
            budget.charge(budget.VOICE, 100)
        self.assertNotIn(budget.VOICE, self.state()["used"])

    def test_reel_lite_recovery_respects_sibling_and_headroom(self):
        self.observe(25)
        self.assertEqual(set(self.admit()), {"instagram", "shorts"})
        jobs = self.state()["jobs"]
        self.assertEqual(jobs["worker-1:shorts"]["allocated"], budget.COSTS["shorts"])
        reel = jobs["worker-1:instagram"]["allocated"]
        self.assertEqual(reel[budget.STRUCTURED], 12)
        self.assertEqual(reel[budget.VOICE], 3)
        self.assertEqual(reel[budget.CREATIVE], 7)

    def test_reel_lite_allowance_is_shared_across_resumes_and_holds_are_diagnosed(self):
        self.admit()
        self.bundle("shorts")
        for _ in range(10):
            budget.charge(budget.STRUCTURED, 100)
        campaign.fail("instagram", WaitingForProvider("invalid captions"))
        budget.finish("instagram", "WAITING_FOR_PROVIDER")
        first = self.finalize()
        self.now = first["next_retry_at"] + 1
        self.worker(2)
        self.assertEqual(self.admit(), ["instagram"])
        self.assertEqual(self.state()["jobs"]["worker-2:instagram"]["allocated"][budget.STRUCTURED], 6)
        for _ in range(6):
            budget.charge(budget.STRUCTURED, 100)
        with patch("production_budget.record") as report, self.assertRaises(budget.BudgetHold):
            budget.charge(budget.STRUCTURED, 100)
        report.assert_called_once_with("RESERVATION_HOLD", reason="reservation_exhausted",
            model=budget.STRUCTURED, reserved=0, allocated=6, worker_used=6, day_used=16)
        self.now += campaign.LEASE + 1
        self.worker(3)
        self.assertEqual(self.admit(), [])
        self.assertEqual(self.state()["used"][budget.STRUCTURED], 16)

    def test_caption_hold_after_last_pickup_resumes_without_new_voice_quota(self):
        self.admit()
        self.bundle("shorts")
        path = self.root / "voice.wav"
        text = "மீனா வந்தாள்"
        inputs = (text, "Story", "Sulafat", "story")
        for _ in range(budget.COSTS["instagram"][budget.VOICE]):
            budget.charge(budget.VOICE, 100)
        campaign.stage("narration", inputs, lambda: "original")
        campaign.rejected_take(inputs, reject=True)
        path.write_bytes(b"last pickup")
        campaign.stage("pickup", inputs, lambda: "pickup", lambda _: [path])
        sa = SentenceAudio(text, path, 2, 0, "Story", take_inputs=inputs, pickup=True)
        with patch("caption_engine._transcribe_one", side_effect=InvalidTranscript("bad timing")), \
                self.assertRaises(WaitingForProvider):
            transcribe_voice([sa], engine=Mock())
        self.assertTrue(campaign.rejected_take(inputs))
        budget.finish("instagram", "WAITING_FOR_PROVIDER")
        self.assertEqual(self.finalize()["state"], "PARTIALLY_COMPLETED")
        self.now += 301
        self.worker(2)
        self.assertEqual(self.admit(), ["instagram"])
        with self.assertRaises(budget.BudgetHold):
            budget.charge(budget.VOICE, 100)
        restored = model_routing.STATE_DIR / "restored.wav"
        campaign.stage("pickup", inputs, lambda: self.fail("regenerated pickup"), lambda _: [restored])
        self.assertEqual(restored.read_bytes(), b"last pickup")
        sa.audio_path = restored
        with patch.dict(os.environ, TAMIL_ASR_MODEL_DIR=""), patch("caption_engine._transcribe_one",
                side_effect=lambda track, *_: setattr(track, "spoken_cues",
                    [dict(start=0, end=2, text=text, en="Meena arrived")])):
            transcribe_voice([sa], engine=Mock())
        self.assertEqual(sa.spoken_cues[0]["text"], text)

    def test_transfer_outage_does_not_reopen_permanent_sibling_rejection(self):
        self.admit()
        self.bundle("shorts")
        campaign.fail("instagram", TranscriptMismatch("rejected pickup"))
        with patch("campaign.download", side_effect=campaign.TransferHold("unavailable")):
            result = self.finalize()
        self.assertEqual(result["state"], "FAILED_PERMANENT")
        self.assertFalse(campaign.summary(result)[1]["retry_eligible"])
        self.assertNotIn("staging-validation.json", self.saved)

    def test_interrupted_repair_restores_only_the_splice_source(self):
        self.admit()
        path = self.root / "original.wav"
        line = "மீனா நின்றாள். மணி அடித்தது. ரவி பார்த்தார்."
        inputs = (line, "Story", "Charon", "story")
        tone = Sine(220).to_audio_segment(duration=1500)
        pause = AudioSegment.silent(500, frame_rate=44100)
        with (tone + pause + tone + pause + tone).export(path, format="wav"):
            pass
        campaign.stage("narration", inputs, lambda: "original.wav", lambda _: [path])
        plan = (1750, 3750, "மணி அடித்தது.", campaign.file_hash(path))
        campaign.rejected_take(inputs, reject=True, repair=plan)
        self.now += campaign.LEASE + 1
        self.worker(2)
        self.admit()
        def synthesize(text, output, section, pickup):
            self.assertEqual((text, section, pickup), (plan[2], "Story", True))
            with Sine(440).to_audio_segment(duration=1200).export(output, format="wav"):
                pass
            return self.root/"replacement.wav"
        with patch("natural_speech.GEMINI_API_KEY", "fixture"), patch("natural_speech.genai.Client"), \
                patch("natural_speech.GeminiNarrator.synthesize", side_effect=synthesize) as request:
            engine = TTSEngine(output_dir=self.root, purpose="story", provider="gemini", expressive_voice="Charon")
            with patch.object(engine, "_duration", return_value=4.7):
                track, = engine.generate_scene_audio([{"sentences": [line]}], "resume")
        request.assert_called_once()
        self.assertTrue(track.pickup)
        self.assertFalse(track.spoken_cues)
        with track.audio_path.open("rb") as stream:
            result = AudioSegment.from_wav(stream)
        self.assertEqual(result[:1500].raw_data, tone.raw_data)
        self.assertEqual(result[-1500:].raw_data, tone.raw_data)
        self.assertNotEqual(campaign.file_hash(track.audio_path), plan[3])
        self.assertTrue(campaign.rejected_take(inputs))

    def test_bad_take_not_reused_after_runner_restart(self):
        self.admit()
        inputs = ("text", "story", "voice", "story")
        campaign.stage("narration", inputs, lambda: "bad")
        campaign.rejected_take(inputs, reject=True)
        self.now += campaign.LEASE + 1
        self.worker(2)
        self.admit()
        self.assertTrue(campaign.rejected_take(inputs))
        campaign.stage("pickup", inputs, lambda: "bad retake")
        campaign.rejected_take(inputs, reject=True, pickup=True)
        self.now += campaign.LEASE + 1
        self.worker(3)
        self.admit()
        with self.assertRaisesRegex(RejectedOutput, "both rejected"):
            campaign.rejected_take(inputs)

    def test_rendered_reel_recovers_during_text_outage_but_never_skips_av_review(self):
        self.admit()
        campaign.stage("render", "fixture", lambda: {"render": "saved"})
        self.now += campaign.LEASE + 1
        self.worker(2)
        manager = Manager(clock=lambda: self.now)
        with manager.transaction() as state:
            manager.entry(state, "text/"+budget.CREATIVE).update(
                circuit="OPEN", reason="transient", status_code=503, next_attempt=self.now+500)
        with patch("time.sleep") as sleep:
            self.assertEqual(self.admit(), ["instagram"])
            sleep.assert_not_called()
        self.assertEqual(campaign.stage("render", "fixture", self.fail), {"render": "saved"})
        with self.assertRaises(RoutesExhausted):
            manager.run("text", [budget.CREATIVE], budget.CREATIVE, self.fail)
        self.now += campaign.LEASE + 1
        self.worker(3)
        with Manager().transaction() as state:
            Manager.entry(state, "av_review/"+budget.CREATIVE).update(circuit="OPEN", next_attempt=self.now+500)
        self.assertEqual(self.admit(), [])
        self.assertFalse(self.current()["approved"])

    def test_run_273_short_waits_for_text_probe_after_research(self):
        self.admit()
        manager = Manager(clock=lambda: self.now, sleep=Mock())
        with manager.transaction() as state:
            manager.entry(state, "text/"+budget.CREATIVE).update(
                circuit="OPEN", reason="transient", status_code=503, next_attempt=self.now+280)
        with patch("fact_short.Manager", return_value=manager):
            fact_short._wait_for_script_route()
            manager.sleep.assert_called_once_with(281)
            manager.sleep.reset_mock()
            with manager.transaction() as state:
                state["providers"]["text/"+budget.CREATIVE]["next_attempt"] = self.now+900
            fact_short._wait_for_script_route()
            manager.sleep.assert_not_called()
            self.assertIsNone(manager.admit("text/"+budget.CREATIVE, True))

    def test_ollama_discards_generated_prose_and_requires_pinned_local_model(self):
        client = Mock()
        tags = client.get.return_value
        tags.status_code = client.post.return_value.status_code = 200
        model = dict(name=ollama_leads.MODEL, digest="changed", details={"format": "gguf"})
        tags.json.return_value = {"models": [model]}
        choices = ["one", "two"]
        with self.assertRaises(ValueError):
            ollama_leads.select(client, choices)
        client.post.assert_not_called()
        model["digest"] = ollama_leads.DIGEST
        def response(score):
            return dict(model=ollama_leads.MODEL, done=True, done_reason="stop",
                        response=json.dumps(dict(visual="Invented claims", motion=score, familiar=2, simplicity=1)))
        client.post.return_value.json.side_effect = [
            response(1), response(2), response(2), response(1),
            response(1), response(2), response(1), response(2),
            response(3), response(3), response(True)]
        self.assertEqual(ollama_leads.select(client, choices), 1)
        self.assertIsNone(ollama_leads.select(client, choices))
        self.assertIsNone(ollama_leads.select(client, choices))
        with self.assertRaises(ValueError):
            ollama_leads.select(client, choices)
        self.assertFalse(client.trust_env)
        for call in client.post.call_args_list:
            self.assertEqual(call.args[0], "http://127.0.0.1:11434/api/generate")
            self.assertFalse(call.kwargs["allow_redirects"])

    def test_runner_process_receives_no_secrets_and_cannot_inject_question(self):
        with patch("ollama_leads.subprocess.run", return_value=SimpleNamespace(stdout='"untrusted"')) as run:
            self.assertIsNone(ollama_leads.rank(["one", "two"]))
        self.assertEqual(set(run.call_args.kwargs["env"]), {"PATH"})

    @patch.dict(os.environ, ENABLE_OLLAMA_SHORT_LEADS="true", PRODUCTION_FORMAT="shorts")
    def test_ranked_question_still_requires_research_and_survives_restart(self):
        self.admit()
        self.enterContext(patch("fact_short.Manager", return_value=Manager(clock=lambda: self.now)))
        engine = Mock(used_topics=[])
        engine.research_topic.side_effect = WaitingForProvider("research outage")
        with patch("fact_short.GeminiEngine", return_value=engine), \
                patch("ollama_leads.rank", side_effect=lambda choices: choices[1]) as rank, \
                patch("fact_short._produce_topic") as produce:
            for worker in (1, 2):
                if worker == 2:
                    self.now += campaign.LEASE + 1
                    self.worker(2)
                    self.admit()
                with self.assertRaises(WaitingForProvider):
                    fact_short.produce("2026-12-18")
            rank.assert_called_once()
            engine.generate_topic.assert_not_called()
            produce.assert_not_called()
            self.assertEqual(engine.research_topic.call_count, 2)
            lead = engine.research_topic.call_args.args[0]
            self.assertEqual(lead, {"topic": ollama_leads.ALTERNATIVES[lead["category"]], "category": lead["category"]})
            self.assertEqual(engine.used_topics, [lead["topic"]])
            self.assertFalse(self.current()["approved"])

    @patch.dict(os.environ, ENABLE_OLLAMA_SHORT_LEADS="true", PRODUCTION_FORMAT="shorts")
    def test_ollama_abstention_saves_flash_and_propagates_research_quota_hold(self):
        self.admit()
        self.enterContext(patch("fact_short.Manager", return_value=Manager(clock=lambda: self.now)))
        engine = Mock(used_topics=[])
        with patch("ollama_leads.rank", return_value=None) as rank, \
                patch("fact_short.GeminiEngine", return_value=engine):
            for flags in (dict(ENABLE_OLLAMA_SHORT_LEADS="false"), dict(DRY_RUN="false"),
                          dict(PRODUCTION_FORMAT="instagram")):
                with patch.dict(os.environ, flags):
                    self.assertIsNone(fact_short._ranked_lead(engine, "Space and AI", {}))
            self.assertIsNone(fact_short._ranked_lead(engine, "Trending Topics", {}))
            self.assertIsNone(fact_short._ranked_lead(engine, "Space and AI", {
                "short_topics": [fact_short.EVERGREEN_QUESTIONS["Space and AI"]]}))
            rank.assert_not_called()
            engine.research_topic.side_effect = budget.BudgetHold("quota")
            with self.assertRaises(budget.BudgetHold):
                fact_short.produce("2026-12-18")
            rank.assert_called_once()
            engine.generate_topic.assert_not_called()
            engine.research_topic.assert_called_once()
            lead = engine.research_topic.call_args.args[0]
            self.assertEqual(lead["topic"], fact_short.EVERGREEN_QUESTIONS[lead["category"]])
            self.assertEqual(set(lead), {"topic", "category"})

    @patch.dict(os.environ, ENABLE_OLLAMA_SHORT_LEADS="true", PRODUCTION_FORMAT="shorts")
    def test_curated_leads_skip_used_question_and_require_evidence_after_abstention(self):
        self.admit()
        day = "2026-12-30"
        first = "Funny and unbelievable facts"
        engine = Mock(used_topics=[fact_short.EVERGREEN_QUESTIONS[first]])
        engine.research_topic.side_effect = [Abstained("no evidence"), {"evidence": ["verified"]}]
        with patch("fact_short.GeminiEngine", return_value=engine), patch("ollama_leads.rank") as rank, \
                patch("fact_short._produce_topic", return_value="approved") as render:
            self.assertEqual(fact_short.produce(day), "approved")
        self.assertEqual(engine.research_topic.call_count, 2)
        self.assertEqual(engine.research_topic.call_args_list[0].args[0]["topic"], ollama_leads.ALTERNATIVES[first])
        self.assertEqual(render.call_args.args[1], {"evidence": ["verified"]})
        engine.generate_topic.assert_not_called()
        engine.reference_first_short.assert_not_called()
        rank.assert_not_called()

    @patch.dict(os.environ, ENABLE_OLLAMA_SHORT_LEADS="true", PRODUCTION_FORMAT="shorts")
    def test_two_exhausted_questions_rotate_before_metered_discovery(self):
        self.admit()
        category = "Funny and unbelievable facts"
        history = {"short_topics": [ollama_leads.ALTERNATIVES[category].upper()]}
        engine = Mock(used_topics=[fact_short.EVERGREEN_QUESTIONS[category]])
        engine.research_topic.side_effect = WaitingForProvider("research unavailable")
        with patch("fact_short.GeminiEngine", return_value=engine), patch("ollama_leads.rank", return_value=None), \
                patch("fact_short.Manager", return_value=Manager(clock=lambda: self.now)):
            for worker in (1, 2):
                if worker == 2:
                    self.now += campaign.LEASE + 1
                    self.worker(2)
                    self.admit()
                with self.assertRaises(WaitingForProvider):
                    fact_short.produce("2026-12-30", journal=history)
        engine.generate_topic.assert_not_called()
        self.assertEqual(engine.research_topic.call_args_list[0], engine.research_topic.call_args_list[1])
        self.assertNotEqual(engine.research_topic.call_args.args[0]["category"], category)

    def test_503_uses_local_question_not_local_evidence(self):
        self.admit()
        engine = Mock(used_topics=[])
        category = "Everyday science and technology"
        outage = RoutesExhausted("text", ("transient", 503, 0))
        engine.generate_topic.side_effect = outage
        lead = fact_short._short_lead(engine, category, {})
        self.assertEqual(set(lead), {"category", "topic"})
        self.assertIn(lead["topic"], engine.used_topics)
        for cat in (category, "Trending Topics"):
            with self.assertRaises(RoutesExhausted):
                fact_short._short_lead(engine, cat, {})
        for error in (budget.BudgetHold("quota"), RoutesExhausted("text", ("configuration", 404, 0)),
                      RejectedOutput("rejected")):
            engine.generate_topic.side_effect = error
            with self.assertRaises(type(error)):
                fact_short._short_lead(engine, "Space and AI", {})

    def test_shared_503_allows_research_question_but_not_a_disabled_route(self):
        self.admit()
        manager = Manager(clock=lambda: self.now)
        key = "text/" + budget.CREATIVE
        with manager.transaction() as state:
            manager.entry(state, key).update(circuit="OPEN", reason="transient", status_code=503,
                                             next_attempt=self.now+650)
        engine = Mock(used_topics=[])
        engine.generate_topic.side_effect = RoutesExhausted("text", None)
        with patch("fact_short.Manager", return_value=manager):
            lead = fact_short._short_lead(engine, "Space and AI", {})
            self.assertEqual(set(lead), {"topic", "category"})
            self.assertIsNone(manager.admit(key, True))
            with manager.transaction() as state:
                state["providers"][key]["enabled"] = False
            with self.assertRaises(RoutesExhausted):
                fact_short._short_lead(engine, "India explained", {})
        self.assertFalse(self.state()["used"])

    def test_run_278_waits_for_confirmed_overload_without_early_debits(self):
        self.admit()
        key = "text/" + budget.CREATIVE
        with Manager().transaction() as health:
            Manager.entry(health, key).update(circuit="OPEN", reason="transient", status_code=503,
                                               next_attempt=self.now+600)
            Manager.entry(health, "footage/unused").update(circuit="OPEN", next_attempt=self.now+7200)
        for dest in ("instagram", "shorts"):
            campaign.fail(dest, RoutesExhausted("text", None))
        first = self.finalize()
        self.assertEqual(first["next_retry_at"], self.now+600)
        self.worker(2)
        def advance(delay):
            self.assertEqual(self.current()["worker"], "worker-1")
            self.assertFalse(self.state()["used"])
            self.now += delay
        with patch("time.sleep", side_effect=advance) as sleep:
            self.assertEqual(set(self.admit()), {"instagram", "shorts"})
        sleep.assert_called_once_with(601)
        self.assertEqual(self.current()["reservation_id"], first["reservation_id"])
        self.assertIsNotNone(Manager(clock=lambda: self.now).admit(key, True)[1])

    def test_fresh_revision_respects_existing_shared_overload(self):
        with Manager().transaction() as health:
            Manager.entry(health, "text/"+budget.CREATIVE).update(
                circuit="OPEN", reason="transient", status_code=503, next_attempt=self.now+400)
        with patch("time.sleep", side_effect=lambda delay: setattr(self, "now", self.now+delay)) as sleep:
            self.assertEqual(set(self.admit()), {"instagram", "shorts"})
        sleep.assert_called_once_with(401)
        self.assertEqual(self.current()["attempts"], 1)
        self.assertFalse(self.state()["used"])

    def test_overload_wait_is_bounded_by_reset_and_rechecks_emergency_stop(self):
        key = "text/" + budget.CREATIVE
        with Manager().transaction() as health:
            Manager.entry(health, key).update(circuit="OPEN", reason="transient", status_code=503,
                                               next_attempt=self.now+901)
        with patch("time.sleep") as sleep:
            self.assertEqual(self.admit(), [])
            sleep.assert_not_called()
        self.worker(2)
        self.now += 400
        before = self.state()
        with patch("production_budget.day_bounds", return_value=("same", self.now+500)), \
                patch("time.sleep") as sleep, self.assertRaisesRegex(budget.BudgetHold, "not yet eligible"):
            self.admit()
        sleep.assert_not_called()
        def stop(delay):
            self.now += delay
            with Manager().transaction() as health:
                health["flags"]["emergency_shutdown"] = True
        with patch("time.sleep", side_effect=stop) as sleep, self.assertRaises(WaitingForProvider):
            self.admit()
        sleep.assert_called_once_with(502)
        self.assertEqual(self.state(), before)

    def test_recovery_rejects_incomplete_or_unverified_quota_without_dispatch(self):
        self.admit()
        self.now += campaign.LEASE+1
        for changes in ({"models": {}}, {"dedicated_project": False}, {"no_paid_overages": False},
                        {"verified_at": "not-a-date"}, {"models": {budget.VOICE: {"free": True, "remaining": 5}}}):
            with self.subTest(changes=changes):
                self.assertFalse(due(self.state(), dict(self.observation, **changes), "revision", "test", self.now))

    def test_failed_editorial_revision_resumes_without_repeating_scorecard(self):
        self.admit()
        engine = Mock(model_name="fixture", fallback_models=[])
        scores = dict.fromkeys(CRITERIA, 10)
        verdict = dict(scores=scores, unsupported_claims=[], warnings=[], fixes=[])
        revise = Mock(side_effect=[RoutesExhausted("text", ("transient", 503, 0)), {"line":"fixed"}])
        with patch("editorial_review._generate_with_retry", side_effect=[
                json.dumps(dict(verdict, fixes=["fix the opening"])), json.dumps(verdict)]) as ask:
            with self.assertRaises(RoutesExhausted):
                approve(engine, "fiction", {"line":"draft"}, {}, revise, factual=False)
            self.now += campaign.LEASE + 1
            self.worker(2)
            self.admit()
            draft, receipt = approve(engine, "fiction", {"line":"draft"}, {}, revise, factual=False)
        self.assertEqual(ask.call_count, 2)
        self.assertEqual(revise.call_count, 2)
        self.assertEqual((draft, receipt["status"]), ({"line":"fixed"}, "APPROVED"))

    def test_skipped_admission_cannot_finalize_a_restored_campaign(self):
        self.admit()
        before = self.state()
        with patch.dict(os.environ, ADMISSION_OUTCOME="skipped"), self.assertRaises(SystemExit):
            campaign.report()
        self.assertIn("Admission was skipped", (self.root/"summary").read_text())
        self.assertEqual(self.state(), before)
        self.assertNotIn("staging-validation.json", self.saved)

    def test_missing_campaign_reports_admission_hold(self):
        with patch.dict(os.environ, ADMISSION_REASON="WAITING_FOR_QUOTA"), self.assertRaises(SystemExit):
            campaign.report()
        summary = (self.root/"summary").read_text()
        self.assertIn("WAITING_FOR_QUOTA", summary)
        self.assertNotIn("KeyError", summary)
        self.assertFalse(self.saved)

    def test_provider_preview_never_unlocks_staging(self):
        self.admit()
        campaign.fail("instagram", RoutesExhausted("text", ("transient", 503, 0)))
        output = self.root/"outputs"
        with patch.dict(os.environ, GITHUB_OUTPUT=str(output)), self.assertRaises(SystemExit):
            campaign.report()
        self.assertIn("offline_preview=true", output.read_text())
        self.assertFalse(self.current()["approved"])
        self.assertNotIn("staging-validation.json", self.saved)

    def test_full_outage_exhausts_policy_not_quota(self):
        self.admit()
        op = Mock(side_effect=http(503))
        manager = Manager(clock=lambda: self.now, sleep=Mock())
        with self.assertRaises(RoutesExhausted):
            campaign.stage("script", {}, lambda: manager.run("text", [budget.CREATIVE], budget.CREATIVE, op))
        self.assertEqual(op.call_count, 3)
        self.assertEqual(manager.sleep.call_count, 2)
        c = self.finalize()
        self.assertGreater(c["next_retry_at"], self.now)
        self.assertEqual(c["state"], "WAITING_FOR_PROVIDER")

    def test_expired_worker_and_concurrent_recovery(self):
        self.admit()
        original = self.current()["id"]
        with self.assertRaises(budget.BudgetHold):
            self.admit()
        self.worker(2)
        with self.assertRaises(budget.BudgetHold):
            self.admit()
        self.now += campaign.LEASE+1
        self.admit()
        self.assertEqual(self.current()["id"], original)
        with patch.dict(os.environ, BUDGET_WORKER_ID="worker-1"), self.assertRaises(budget.BudgetHold):
            budget.charge(budget.CREATIVE, 10)

    def test_early_resume_reports_wait_without_claiming_previous_worker(self):
        self.admit()
        campaign.fail("instagram", RoutesExhausted("text", ("transient", 503, 0)))
        self.finalize()
        self.worker(2)
        before = self.state()
        with patch("time.sleep") as sleep, self.assertRaises(budget.BudgetHold) as held:
            self.admit()
        sleep.assert_not_called()
        with patch.dict(os.environ, ADMISSION_REASON=str(held.exception)), self.assertRaises(SystemExit):
            campaign.report()
        self.assertIn("STAGING WAITING", (self.root/"summary").read_text())
        self.assertEqual(self.state(), before)

    def test_near_expiry_resume_waits_then_rechecks_original_reservation(self):
        self.admit()
        campaign.fail("instagram", RoutesExhausted("text", ("transient", 503, 0)))
        first = self.finalize()
        self.worker(2)
        self.now = first["next_retry_at"] - 15
        with patch("time.sleep", side_effect=lambda delay: setattr(self, "now", self.now+delay)) as sleep:
            self.assertTrue(self.admit())
        sleep.assert_called_once_with(16)
        self.assertEqual(self.current()["reservation_id"], first["reservation_id"])
        self.assertEqual(self.current()["worker"], "worker-2")

    def test_missing_and_bad_hash_rebuild_only_damaged_stage(self):
        self.admit()
        result = model_routing.STATE_DIR/"voice.wav"
        def make():
            result.write_bytes(b"verified fixture")
            return "take"
        producer = Mock(side_effect=make)
        def run():
            campaign.stage("research", {}, lambda: ["evidence"])
            campaign.stage("narration", "approved", producer, lambda _: [result])
        run()
        self.now += campaign.LEASE+1
        self.worker(2)
        self.admit()
        result = model_routing.STATE_DIR/"restored.wav"
        run()
        self.assertEqual(result.read_bytes(), b"verified fixture")
        producer.assert_called_once()
        for corrupt in (False, True):
            ref = next(e["artifact"] for e in self.current()["stages"].values() if e["stage"] == "narration")
            blob = self.root/ref["artifact"]
            if corrupt:
                (blob/"0").write_bytes(_cipher().encrypt(b"different"))
            else:
                blob.rename(blob.with_suffix(".missing"))
            run()
        self.assertEqual(producer.call_count, 3)
        self.assertEqual(campaign.stage("research", {}, self.fail), ["evidence"])
        with patch("campaign.download", side_effect=campaign.TransferHold()), self.assertRaises(campaign.TransferHold):
            run()
        self.assertEqual(producer.call_count, 3)

    def test_abrupt_stop_after_each_stage(self):
        self.admit()
        for number, stage in enumerate(("research", "script", "editorial", "narration", "render"), 2):
            campaign.stage(stage, "input", lambda: {"stage":stage})
            self.now += campaign.LEASE+1
            self.worker(number)
            self.admit()
            self.assertEqual(campaign.stage(stage, "input", self.fail), {"stage":stage})

    def test_insufficient_capacity_never_charges_and_old_observation_rejected(self):
        self.observe(1)
        self.assertEqual(self.admit(), [])
        self.assertEqual(self.current()["state"], "WAITING_FOR_QUOTA")
        with self.assertRaises(budget.BudgetHold):
            budget.charge(budget.CREATIVE, 10)
        self.assertEqual(self.state()["used"], {})
        self.now += 86400
        self.worker(2)
        with self.assertRaises(budget.BudgetHold):
            self.admit()
        self.observe()
        self.assertTrue(self.admit())

    def test_key_or_project_change_rejected(self):
        self.admit()
        self.now += campaign.LEASE+1
        self.worker(2)
        for field in ("project_id", "key_sha256"):
            with patch.dict(os.environ, ZERO_BUDGET_SNAPSHOT=json.dumps(dict(self.observation, **{field:"other"}))), \
                    self.assertRaises(budget.BudgetHold):
                self.admit()

    def test_timeout_debit_and_checkpoint_failure(self):
        self.admit()
        def timeout(_):
            budget.charge(budget.CREATIVE, 10)
            raise TimeoutError()
        with self.assertRaises(RoutesExhausted):
            Manager().run("text", [budget.CREATIVE], budget.CREATIVE, timeout, attempts=1)
        self.assertEqual(self.state()["used"][budget.CREATIVE], 1)
        def response():
            self.persist.side_effect = OSError("state unavailable")
            return {"answer":42}
        with self.assertRaises(OSError):
            campaign.stage("script", {}, response)
        with self.assertRaises(budget.BudgetHold):
            budget.charge(budget.CREATIVE, 10)
        self.worker(2)
        self.assertEqual(next(iter(self.current()["stages"].values()))["status"], "RUNNING")

    def test_checkpoint_rejection_does_not_advertise_unconfirmed_retry(self):
        self.admit()
        (self.root / ".checkpoint-unconfirmed").write_text("GH013: rejected")
        with patch.dict(os.environ, QUOTA_STATE_GIT=str(self.root)), self.assertRaises(SystemExit):
            campaign.report()
        report = (self.root / "summary").read_text()
        self.assertIn("GH013", report)
        self.assertNotIn("next_retry_at", report)
        self.assertNotIn("WAITING_FOR_QUOTA", report)

    def test_no_outputs_fail_closed_and_stop_after_deadline(self):
        self.admit()
        campaign.fail("instagram", RoutesExhausted("text", ("transient", 503, 0)))
        with self.assertRaises(SystemExit):
            campaign.report()
        self.assertIn("STAGING WAITING", (self.root/"summary").read_text())
        self.now += campaign.WINDOW+1
        self.worker(2)
        with self.assertRaises(budget.BudgetHold):
            self.admit()
        self.assertFalse(due(self.state(), self.observation, "revision", "test", self.now))

    def test_rejected_output_no_provider_retry_or_auto_resume(self):
        self.admit()
        rejected = Mock(side_effect=RejectedOutput("quality"))
        with self.assertRaises(RejectedOutput):
            campaign.stage("editorial", {}, lambda: Manager().run(
                "text", [budget.CREATIVE], budget.CREATIVE, rejected))
        rejected.assert_called_once()
        self.assertEqual(campaign.summary(self.finalize())[0], "STAGING FAILED")
        self.now += 600
        self.worker(2)
        with self.assertRaises(budget.BudgetHold):
            self.admit()

    def test_mixed_rejection_and_503_reports_both_without_false_retry(self):
        self.admit()
        campaign.fail("instagram", TranscriptMismatch("wrong"))
        campaign.fail("instagram", RejectedOutput("wrapper"))
        campaign.fail("shorts", RoutesExhausted("text", ("transient", 503, 0)))
        label, details = campaign.summary(self.finalize())
        self.assertEqual(label, "STAGING FAILED")
        self.assertIsNone(details["next_retry_at"])
        self.assertFalse(details["retry_eligible"])
        self.assertEqual(details["failures"]["instagram"]["failure"], "TranscriptMismatch")
        self.assertEqual(details["failures"]["shorts"]["status"], "WAITING_FOR_PROVIDER")
        self.assertNotIn("staging-validation.json", self.saved)

    def test_short_research_resumes_at_failed_expanded_question(self):
        self.admit()
        self.bundle("instagram")
        engine = GeminiEngine.__new__(GeminiEngine)
        engine.used_topics, engine._save_used_topics = [], Mock()
        engine.model_name, engine.client, engine.fallback_models = budget.CREATIVE, Mock(), []
        engine.generate_topic = Mock(return_value={"topic": "Unsupported premise"})
        engine.research_topic = Mock(side_effect=Abstained("no evidence"))
        pages = [dict(title=f"Steam engine {i}", url=f"https://example.org/{i}",
                      sentences=[f"Steam engine {i} drove workshop {j}." for j in range(3)]) for i in range(3)]
        outage = RoutesExhausted("text", ("transient", 503, 0))
        with patch.dict(os.environ, PRODUCTION_FORMAT="shorts"), \
                patch("fact_short.GeminiEngine", return_value=engine), \
                patch("fact_short._produce_topic", return_value="approved") as render, \
                patch("gemini_engine.fetch_pages", side_effect=[pages[:2], pages[2:]]) as fetch, \
                patch("gemini_engine._generate_with_retry", side_effect=[
                    "Steam engine", "NONE", outage, "What did steam engines drive?",
                    "[[0,0],[0,1],[1,0],[1,1]]"]) as ask:
            with self.assertRaises(RoutesExhausted):
                fact_short.produce("2026-12-25")
            budget.finish("shorts", "WAITING_FOR_PROVIDER")
            self.assertEqual(self.finalize()["state"], "PARTIALLY_COMPLETED")
            self.now += 601
            self.worker(2)
            self.assertEqual(self.admit(), ["shorts"])
            self.assertEqual(fact_short.produce("2026-12-25"), "approved")
            engine.research_topic.assert_called_once()
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(ask.call_count, 5)
            self.assertEqual(ask.call_args_list[2].kwargs["max_attempts"], 1)
            self.assertEqual(ask.call_args_list[2].args[2], ask.call_args_list[3].args[2])
            self.assertEqual(ask.call_args.kwargs["route_kind"], "reference_selection")
            self.assertEqual(len(render.call_args.args[1]["evidence"]), 4)

    def test_transient_codes_recover_with_jitter_and_retry_after(self):
        self.admit()
        for code, failures, delay in [(408,1,0), (500,1,0), (502,1,0), (503,1,0),
                                      (503,2,0), (504,1,0), (503,1,30), (503,1,600)]:
            with self.subTest(code=code, failures=failures, delay=delay):
                start = self.now
                def sleep(seconds):
                    self.now += seconds
                op = Mock(side_effect=[http(code, {"Retry-After":str(delay)})]*failures + ["ok"])
                mgr = Manager(clock=lambda: self.now, sleep=sleep)
                self.assertEqual(mgr.run(str(start), [budget.CREATIVE], budget.CREATIVE, op), "ok")
                self.assertGreaterEqual(self.now-start, delay)
                self.assertEqual(op.call_count, failures+1)

    def test_route_allowlist_and_429_do_not_downgrade_creative_work(self):
        self.admit()
        self.assertEqual(free_tier.routes("text", "paid", [budget.STRUCTURED]), [budget.CREATIVE])
        self.assertEqual(free_tier.routes("spoken_captions", "paid", []), [budget.STRUCTURED])
        op = Mock(side_effect=http(429))
        with self.assertRaises(budget.BudgetHold):
            Manager().run("text", [budget.CREATIVE], budget.CREATIVE, op)
        op.assert_called_once()

    def test_simulated_benchmark_cannot_override_reservation_or_validator(self):
        self.admit()
        task = "fixture_only"
        routes = (budget.CREATIVE, budget.STRUCTURED)
        with patch.dict(free_tier.APPROVED_ROUTES, {task:routes}):
            self.assertEqual(free_tier.routes(task, routes[0], routes[1:]), [routes[0]])
            with patch.dict(free_tier.BENCHMARKS, {(task, routes[1]):"offline-fixture"}):
                eligible = free_tier.routes(task, routes[0], routes[1:])
                self.assertEqual(eligible, list(routes))
                calls = []
                def provider(model):
                    budget.charge(model, 10)
                    calls.append(model)
                    if model == routes[0]:
                        raise http(503)
                    return "candidate"
                mgr = Manager()
                self.assertEqual(mgr.run(task, eligible, routes[0], provider, attempts=1), "candidate")
                self.assertEqual(calls, list(routes))
                with budget.ledger() as state:
                    state["jobs"]["worker-1:instagram"]["reserved"][routes[1]] = 0
                self.assertEqual(free_tier.routes(task, routes[0], routes[1:]), [routes[0]])
                invalid = Mock(side_effect=RejectedOutput("veto"))
                with self.assertRaises(RejectedOutput):
                    mgr.run(task, eligible, routes[0], invalid)
                invalid.assert_called_once()
