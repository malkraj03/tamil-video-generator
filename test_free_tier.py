import json
import hashlib
import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import creative_audition
import free_tier
import production_budget as budget
from editorial_review import CRITERIA, approve
from gemini_engine import GeminiEngine, _generate_with_retry
from resilience import Manager, RejectedOutput, RoutesExhausted


class FreeTierTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, FREE_TIER_ONLY="true", AUTOMATION_STATE_GIT="",
                                     ENABLE_SHORTS_REELS="true", ENABLE_YOUTUBE_LONG="true", PRODUCTION_PHASE="PHASE_3",
                                     MODEL_FALLBACK_DAYS="0", PIPELINE_FALLBACK_DAYS="0"))
        for key in list(os.environ):
            if key.startswith("ENABLE_AUTONOMOUS_") or key in (
                    "ENABLE_INSTAGRAM_REELS", "ENABLE_YOUTUBE_SHORTS", "ENABLE_YOUTUBE_LONG_VIDEO", "CONTENT_MODE"):
                os.environ.pop(key)
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch("model_routing.STATE_DIR", Path(root)))
        # Serialize and replay the same instant without rounding a float into the future.
        self.now = int(time.time())
        limits = {m: dict(free=True, rpm=3, rpd=35, remaining=35, tpm=100_000, max_input_tokens=10_000)
                  for m in budget.COSTS["youtube"]}
        self.obs = dict(models=limits, verified_at=datetime.fromtimestamp(self.now, timezone.utc).isoformat(),
                        billing="unbilled", dedicated_project=True, no_paid_overages=True, environment="staging",
                        key_sha256=hashlib.sha256(b"fixture").hexdigest(), source="Google AI Studio")
        self.enterContext(patch.dict(os.environ, GITHUB_ACTIONS="false", GEMINI_API_KEY="fixture",
                                     ZERO_BUDGET_SNAPSHOT=json.dumps(self.obs), DRY_RUN="true",
                                     DELIVERY_ARTIFACT="fixture", PRODUCTION_FORMAT="youtube", QUOTA_STATE_GIT=""))

    def test_persistent_voice_budget_restart_rate_window_and_release(self):
        budget.admit(["youtube"])
        now = [self.now+1]
        def advance(delay):
            now[0] += delay
        with patch("production_budget.time.time", side_effect=lambda: now[0]), patch("production_budget.time.sleep", side_effect=advance):
            for _ in range(10):
                free_tier.reserve(budget.VOICE, 500)
            self.assertGreaterEqual(now[0]-self.now, 180)
            with self.assertRaises(budget.BudgetHold):
                free_tier.reserve(budget.VOICE)
            with self.assertRaises(budget.BudgetHold):
                free_tier.reserve("cloud:gemini-2.5-flash-tts")
        budget.finish("youtube", "INTERRUPTED")
        with budget.ledger() as state:
            self.assertEqual(state["used"][budget.VOICE], 10)
            self.assertEqual(state["jobs"]["fixture:youtube"]["reserved"], {})

    def test_unknown_billing_and_partial_capacity_do_not_admit_dry_run(self):
        with patch.dict(os.environ, ZERO_BUDGET_SNAPSHOT="{}"), self.assertRaises(budget.BudgetHold):
            budget.admit(["youtube"])
        self.obs["models"][budget.CREATIVE]["remaining"] = 9
        with patch.dict(os.environ, ZERO_BUDGET_SNAPSHOT=json.dumps(self.obs)):
            self.assertEqual(budget.admit(list(budget.COSTS), require_all=True), [])
        with budget.ledger() as state:
            self.assertTrue(all(not j["reserved"] for j in state["jobs"].values()))

    def test_lite_cannot_replace_an_unavailable_creative_model(self):
        for task in ("story_outline", "story_script", "text", "av_review", "seo_review"):
            self.assertEqual(free_tier.routes(task, budget.STRUCTURED, ["local"]), [budget.CREATIVE])
        self.assertEqual(free_tier.routes("metadata", budget.CREATIVE, []), [budget.STRUCTURED])

    def test_local_screen_catches_entity_drift_even_with_correct_numbers(self):
        line = "1990ல் 12 கிணறுகள், 2020ல் 7 மட்டுமே. காரணம் இன்னும் தெரியவில்லை."
        self.assertFalse(creative_audition.screen_issues("wells", line))
        for changed in (line.replace("கிணறுகள்", "பூங்காக்கள்"), line.replace("கிணறுகள்", "குளங்கள்"),
                        line.replace("12", "13"), line.replace("தெரியவில்லை", "வறட்சி")):
            self.assertTrue(creative_audition.screen_issues("wells", changed))
        self.assertTrue(creative_audition.screen_issues("key", "ஒரே ஒரு பித்தளை சாவி " * 3))
        self.assertTrue(creative_audition.screen_issues("eclipse", "நிலவின் மீது நிழல். நிலநிழல் குறைவு. எப்போதும் நடக்காது."))

    def test_local_audition_blocks_remote_changed_and_truncated_models(self):
        session = Mock()
        model = dict(name="trial:8b", details={"format": "gguf"}, digest="a"*64)
        session.get.return_value.status_code = 200
        for item in (dict(model, remote_host="remote"), dict(model, name="trial:cloud")):
            session.get.return_value.json.return_value = {"models": [item]}
            with self.assertRaises(ValueError):
                creative_audition.LocalWriter(session, item["name"])
        session.get.return_value.json.return_value = {"models": [model]}
        writer = creative_audition.LocalWriter(session, model["name"])
        self.assertFalse(session.trust_env)
        model["digest"] = "b"*64
        with self.assertRaisesRegex(ValueError, "changed"):
            writer.generate("fixture")
        session.post.assert_not_called()
        model["digest"] = writer.digest
        session.post.return_value.status_code = 200
        session.post.return_value.json.return_value = dict(done=True, done_reason="length", response="partial")
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            writer.generate("fixture")
        self.assertEqual(session.post.call_args.args[0], "http://127.0.0.1:11434/api/generate")
        self.assertFalse(session.post.call_args.kwargs["allow_redirects"])

    def test_candidate_scorecard_is_never_release_approval(self):
        writer = Mock(model="trial:8b", digest="a"*64)
        writer.generate.side_effect = [
            json.dumps(dict(scores=dict.fromkeys(CRITERIA, 10), fixes=[], warnings=[], unsupported_claims=[])),
            '{"scores":{}}']
        with tempfile.TemporaryDirectory() as tmp, patch("free_tier.reserve") as reserve:
            result = creative_audition.audition(writer, Path(tmp)/"trial",
                [("wrong", "unsupported assertion", True), ("invalid", "missing scores", True)])
        reserve.assert_not_called()
        self.assertFalse(result["release_eligible"])
        self.assertEqual(result["trials"]["invalid"]["error"], "MalformedScorecard")
        self.assertEqual(free_tier.routes("text", budget.CREATIVE, [writer.model]), [budget.CREATIVE])

    def test_local_directions_cannot_change_narration_or_drop_scenes(self):
        writer = Mock(model="trial:8b", digest="a"*64)
        scenes = creative_audition.first_season.pilot()["scenes"]
        directions = {str(s["scene_number"]): "Action " + str(s["scene_number"]) for s in reversed(scenes)}
        writer.generate.side_effect = lambda prompt, schema: json.dumps(
            {k: directions[k] for k in schema["required"] if k in directions})
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "valid"
            creative_audition.shot_draft(writer, folder)
            result = json.loads((folder / "shot-draft.json").read_text())
            self.assertFalse(result["release_eligible"])
            self.assertEqual([s["narration"] for s in result["scenes"]], [s["narration"] for s in scenes])
            self.assertEqual(result["scenes"][0]["proposed_direction"], "Action 1")
            del directions["2"]
            with self.assertRaisesRegex(ValueError, "scene directions"):
                creative_audition.shot_draft(writer, Path(tmp) / "missing")

    def test_other_worker_cannot_spend_reserved_capacity_and_cancel_returns_only_unused(self):
        self.obs["models"][budget.VOICE]["remaining"] = 10
        with patch.dict(os.environ, ZERO_BUDGET_SNAPSHOT=json.dumps(self.obs)):
            self.assertEqual(budget.admit(["youtube"]), ["youtube"])
            free_tier.reserve(budget.VOICE, 20)
            with patch.dict(os.environ, DELIVERY_ARTIFACT="other"):
                self.assertEqual(budget.admit(["shorts"]), [])
                with self.assertRaises(budget.BudgetHold):
                    free_tier.reserve(budget.VOICE, 20)
            budget.finish("youtube", "INTERRUPTED")
            with patch.dict(os.environ, DELIVERY_ARTIFACT="later"):
                self.assertEqual(budget.admit(["shorts"]), ["shorts"])
            with budget.ledger() as state:
                self.assertEqual(state["used"], {budget.VOICE: 1})

    def test_staging_carries_approved_formats_across_windows_and_never_unlocks_partial(self):
        self.obs["models"][budget.STRUCTURED].update(rpd=200, remaining=200)
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("daily_delivery.BUNDLE", root))
        self.enterContext(patch("daily_delivery.approved_hash", side_effect=lambda plan, role: role+"-digest"))
        with patch.dict(os.environ, GITHUB_SHA="fixture", GITHUB_RUN_ID="1", ZERO_BUDGET_SNAPSHOT=json.dumps(self.obs)):
            selected = budget.action_plan("new", list(budget.COSTS))
            self.assertEqual(set(selected), {"instagram", "shorts"})
            plan = dict(destinations=selected, errors=[], short={}, vertical={}, brand_version=2,
                        render_review_version=1, seo_version=1)
            for dest in selected:
                budget.finish(dest, "APPROVED")
            (root/"plan.json").write_text(json.dumps(plan))
            budget.staging_checkpoint("validated")
            with self.assertRaisesRegex(budget.BudgetHold, "already attempted"):
                budget.action_plan("new", list(budget.COSTS))
            with patch.dict(os.environ, DRY_RUN="false"), self.assertRaisesRegex(budget.BudgetHold, "Production blocked"):
                budget.action_plan("new", list(budget.COSTS))
            tomorrow = self.now + 86400
            self.obs["verified_at"] = datetime.fromtimestamp(tomorrow, timezone.utc).isoformat()
            with patch.dict(os.environ, DELIVERY_ARTIFACT="second", ZERO_BUDGET_SNAPSHOT=json.dumps(self.obs)), \
                    patch("production_budget.time.time", return_value=tomorrow):
                self.assertEqual(budget.action_plan("new", list(budget.COSTS)), ["youtube"])
                (root/"plan.json").write_text(json.dumps(dict(plan, destinations=["youtube"], long={})))
                with self.assertRaisesRegex(budget.BudgetHold, "quality approval"):
                    budget.staging_checkpoint("validated")
                budget.finish("youtube", "APPROVED")
                with patch.dict(os.environ, QUOTA_STATE_GIT="fixture"), patch("production_budget.checkpoint") as persist:
                    budget.staging_checkpoint("validated")
                    marker = json.loads(persist.call_args.args[0].read_text())
                    self.assertEqual(set(marker["hashes"]), {"vertical", "short", "long"})

    def test_vertical_staging_needs_no_documentary_and_cannot_unlock_one(self):
        self.enterContext(patch.dict(os.environ, ENABLE_SHORTS_REELS="true", ENABLE_YOUTUBE_LONG="false",
                                     GITHUB_SHA="fixture", GITHUB_RUN_ID="1"))
        selected = budget.action_plan("new", list(budget.COSTS))
        self.assertEqual(set(selected), {"instagram", "shorts"})
        for dest in selected:
            budget.finish(dest, "APPROVED")
        plan = dict(destinations=selected, errors=[], short={}, vertical={}, brand_version=2,
                    render_review_version=1, seo_version=1)
        with patch("daily_delivery.read", return_value=plan), patch("daily_delivery.approved_hash", return_value="hash"):
            budget.staging_checkpoint("validated")
        os.environ["DRY_RUN"] = "false"
        self.assertEqual(budget.action_plan("resume", []), [])
        os.environ["ENABLE_YOUTUBE_LONG"] = "true"
        with self.assertRaisesRegex(budget.BudgetHold, "Production blocked"):
            budget.action_plan("resume", [])

    def test_vertical_revision_keeps_capacity_for_export_and_seo(self):
        budget.admit(["instagram"])
        os.environ["PRODUCTION_FORMAT"] = "instagram"
        with budget.ledger() as state:
            state["jobs"]["fixture:instagram"]["reserved"][budget.CREATIVE] = 4
        self.assertTrue(budget.can_revise_vertical())
        free_tier.reserve(budget.CREATIVE, 100)
        weak = dict(scores=dict.fromkeys(CRITERIA, 8), unsupported_claims=[], fixes=["Rewrite"], warnings=[])
        revise = Mock()
        with patch("editorial_review.request", return_value=json.dumps(weak)), self.assertRaisesRegex(RejectedOutput, "withheld"):
            approve(None, "serialized fiction", {"script": "draft"}, {}, revise, factual=False, vertical=True)
        revise.assert_not_called()

    def test_editorial_overload_waits_and_charges_both_flash_calls(self):
        budget.admit(["instagram"])
        os.environ["PRODUCTION_FORMAT"] = "instagram"
        engine = Mock(model_name=budget.CREATIVE, fallback_models=[budget.STRUCTURED])
        overload = RuntimeError("temporarily unavailable")
        overload.code = 503
        card = dict(scores=dict.fromkeys(CRITERIA, 10), unsupported_claims=[], fixes=[], warnings=[])
        send = engine.client.models.generate_content
        send.side_effect = [overload, Mock(text=json.dumps(card))]
        sleep, revise = Mock(), Mock()
        with patch("gemini_engine.Manager", return_value=Manager(sleep=sleep)):
            approve(engine, "serialized fiction", {"script": "draft"}, {}, revise, factual=False)
        sleep.assert_called_once()
        self.assertTrue(60 <= sleep.call_args.args[0] <= 90)
        self.assertEqual([call.kwargs["model"] for call in send.call_args_list], [budget.CREATIVE] * 2)
        revise.assert_not_called()
        with budget.ledger() as state:
            self.assertEqual(state["jobs"]["fixture:instagram"]["used"][budget.CREATIVE], 2)

    def test_editorial_deadlines_leave_short_a_real_flash_attempt(self):
        budget.admit(["instagram", "shorts"], require_all=True)
        engine = Mock(model_name=budget.CREATIVE, fallback_models=[budget.STRUCTURED])
        deadline = RuntimeError("deadline exceeded")
        deadline.code = 504
        send = engine.client.models.generate_content
        def respond(**kwargs):
            if "config" in kwargs:
                raise deadline
            return Mock(text="short topic")
        send.side_effect = respond
        revise = Mock()
        with patch("gemini_engine.Manager", return_value=Manager(sleep=lambda _: None)):
            os.environ["PRODUCTION_FORMAT"] = "instagram"
            with self.assertRaises(RoutesExhausted):
                approve(engine, "serialized fiction", {"script":"draft"}, {}, revise, factual=False)
            revise.assert_not_called()
            os.environ["PRODUCTION_FORMAT"] = "shorts"
            self.assertEqual(_generate_with_retry(engine.client, engine.model_name, "topic"), "short topic")
        self.assertEqual([call.kwargs["model"] for call in send.call_args_list], [budget.CREATIVE] * 3)
        for call in send.call_args_list[:2]:
            config = call.kwargs["config"]
            self.assertGreater(config["http_options"]["timeout"], 180000)
            self.assertIn("scores", config["response_schema"]["required"])
        with budget.ledger() as state:
            self.assertEqual(state["jobs"]["fixture:instagram"]["used"][budget.CREATIVE], 2)
            self.assertEqual(state["jobs"]["fixture:shorts"]["used"][budget.CREATIVE], 1)

    def test_front_door_quota_response_waits_instead_of_switching_models(self):
        err = RuntimeError("daily quota exceeded")
        err.code = 429
        operation = Mock(side_effect=err)
        with patch.dict(os.environ, COST_MODE="ZERO_BUDGET"), self.assertRaisesRegex(budget.BudgetHold, "WAITING_FOR_QUOTA"):
            Manager().run("story_script", ["creative", "lite"], "creative", operation)
        operation.assert_called_once_with("creative")

    def test_held_creative_review_blocks_admission_and_file_upload(self):
        manager = Manager()
        with manager.transaction() as state:
            manager.entry(state, "av_review/"+budget.CREATIVE)["circuit"] = "BLOCKED"
        self.assertEqual(budget.admit(["youtube"]), [])
        with self.assertRaises(budget.BudgetHold):
            budget.before_upload(budget.CREATIVE)

    def test_reference_selection_has_no_billable_search_tool(self):
        budget.admit(["youtube"])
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
