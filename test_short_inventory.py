"""Offline production-worker contracts, including restart boundaries."""
import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import config
import daily_cycle as cycle
import daily_delivery as delivery
import production_budget as budget
import short_inventory as stock
from render_review import DIMENSIONS
from resilience import RoutesExhausted
from seo_package import upload_fields
from tts_engine import TTSEngine


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, GITHUB_ACTIONS="false", GITHUB_SHA="revision",
            GITHUB_RUN_ID="11", GITHUB_OUTPUT=str(self.root/"outputs"), FREE_TIER_ONLY="true",
            COST_MODE="ZERO_BUDGET", DRY_RUN="false", DELIVERY_ARTIFACT="release", GEMINI_API_KEY="fixture",
            AUTOMATION_STATE_GIT="", QUOTA_STATE_GIT="", ENABLE_INSTAGRAM_REELS="true",
            ENABLE_YOUTUBE_SHORTS="true", ENABLE_YOUTUBE_LONG_VIDEO="false", CONTENT_MODE="SHORT_FORM_ONLY",
            PRODUCTION_PHASE="PHASE_1",
            TTS_RECOVERY_HEADROOM="1", LLM_RECOVERY_HEADROOM="1", ENABLE_AUTONOMOUS_PUBLISHING="true"))
        for key in ("PRODUCTION", "QUALITY_REVIEW", "CONTENT_DISCOVERY", "SEO"):
            os.environ["ENABLE_AUTONOMOUS_" + key] = "true"
        self.enterContext(patch("model_routing.STATE_DIR", self.root))
        self.enterContext(patch.object(config, "TEMP_DIR", self.root))
        self.enterContext(patch.object(config, "INSTAGRAM_SERIES_FILE", self.root/"series.json"))
        self.enterContext(patch.object(delivery, "BUNDLE", self.root/"delivery"))
        self.enterContext(patch.object(delivery, "JOURNAL", self.root/"delivery.json"))
        self.journal = {}
        cycle.claim(self.journal, "2026-12-01", "11")
        self.journal["cycle"]["inventory_mode"] = True
        os.environ["PRODUCTION_CYCLE_ID"] = self.journal["cycle"]["cycle_id"]
        (self.root/"staging-validation.json").write_text(json.dumps(
            dict(sha="revision", artifacts={"shorts": {"hash": "s"}, "instagram": {"hash": "i"}})))
        self.observe(17, 23, 7)

    def observe(self, flash, lite, voice):
        models = {m: dict(free=True, rpm=100, rpd=100, tpm=10000, max_input_tokens=9000, remaining=n)
                  for m, n in zip((budget.CREATIVE, budget.STRUCTURED, budget.VOICE), (flash, lite, voice))}
        os.environ["ZERO_BUDGET_SNAPSHOT"] = json.dumps(dict(
            key_sha256=hashlib.sha256(b"fixture").hexdigest(), environment="production", models=models,
            verified_at=datetime.now(timezone.utc).isoformat(), billing="unbilled", dedicated_project=True,
            no_paid_overages=True, source="Google AI Studio"))

    def render(self, journal, dest, folder):
        for model, count in budget.COSTS[dest].items():
            for _ in range(count):
                budget.charge(model, 5)
        return dict(sha256=folder.name, opening=folder.name, topic=folder.name, receipts={}, category="science",
                    folder=folder.name, plan_hash="hash", series_id="a", part=1, handoff={}, casting={})

    def fill(self):
        with patch.object(stock, "render_one", side_effect=self.render), patch.object(stock, "remember_cast"):
            stock.build(self.journal, "fill", self.root/"fill")
            self.assertFalse(delivery.JOURNAL.exists())
            stock.commit(self.root/"fill", "release-fill")
            stock.build(delivery.read(delivery.JOURNAL), "second", self.root/"second")
            stock.commit(self.root/"second", "release-second")
        self.journal = delivery.read(delivery.JOURNAL)

    def test_disabled_documentary_never_enters_pipeline_or_ledger(self):
        with self.assertRaises(budget.BudgetHold):
            budget.admit(["youtube"])
        with patch.object(delivery, "run_pipeline") as provider:
            with self.assertRaises(budget.BudgetHold):
                delivery.add_long({}, "1920x1080")
            with self.assertRaises(budget.BudgetHold):
                budget.action_plan("new", ["youtube"])
            provider.assert_not_called()
        self.fill()
        with budget.ledger() as state:
            self.assertEqual({job["format"] for job in state["jobs"].values()}, {"instagram", "shorts"})
        self.assertEqual(cycle.inventory(self.journal), {"instagram": 1, "shorts": 1, "youtube": 0})

    def test_documentary_flag_requires_proof_and_real_headroom_before_reactivation(self):
        os.environ.update(ENABLE_YOUTUBE_LONG_VIDEO="true",
                          TTS_PROVIDER="gemini", GEMINI_TTS_MODEL=budget.VOICE)
        self.assertFalse(budget.documentary_ready())
        (self.root/"staging-validation.json").write_text(json.dumps(dict(
            sha="revision", artifacts={d: {"hash": d} for d in budget.COSTS})))
        self.observe(11, 19, 1)
        self.assertFalse(budget.documentary_ready())
        self.observe(11, 19, 2)
        self.assertTrue(budget.documentary_ready())
        with budget.ledger() as state:
            self.assertFalse(state["jobs"])

    def test_actions_observation_requires_exact_project(self):
        observation = json.loads(os.environ["ZERO_BUDGET_SNAPSHOT"])
        observation["project_id"] = "dedicated"
        with patch.dict(os.environ, GITHUB_ACTIONS="true", GEMINI_PROJECT_ID="other",
                        ZERO_BUDGET_SNAPSHOT=json.dumps(observation)):
            with self.assertRaises(budget.BudgetHold):
                budget.snapshot(datetime.now().timestamp())
            os.environ["GEMINI_PROJECT_ID"] = "dedicated"
            self.assertEqual(budget.snapshot(datetime.now().timestamp())["project_id"], "dedicated")

    def test_provider_timeout_does_not_count_as_editorial_rejection(self):
        def render(journal, dest, folder):
            if dest == "instagram":
                raise RoutesExhausted("text", ("transient", 504, 0))
            return self.render(journal, dest, folder)

        with patch.object(stock, "render_one", side_effect=render) as renderer:
            stock.build(self.journal, "fill", self.root/"fill")
            stock.build(self.journal, "second", self.root/"second")
            self.assertEqual([call.args[1] for call in renderer.call_args_list], ["instagram", "shorts"])
        self.assertEqual(self.journal["stock_status"], {"instagram":"WAITING_FOR_PROVIDER", "shorts":"APPROVED"})
        self.assertNotIn("instagram", self.journal["review_failures"])
        self.assertEqual(len(self.journal["queues"]["shorts"]), 1)

    def test_speech_headroom_allows_one_and_preserves_other(self):
        self.observe(17, 23, 6)
        self.fill()
        self.assertEqual(self.journal["stock_status"], {"instagram": "APPROVED", "shorts": "WAITING_FOR_QUOTA"})
        self.assertFalse(self.journal["queues"]["shorts"])
        cycle_id = self.journal["cycle"]["cycle_id"]
        self.assertEqual(cycle.claim(self.journal, "2026-12-02", "12"), "done")
        self.assertEqual(cycle.claim(self.journal, "2026-12-03", "13"), "new")
        self.assertEqual(self.journal["cycle"]["cycle_id"], cycle_id)
        os.environ["DELIVERY_ARTIFACT"] = "next-release"
        self.observe(17, 23, 7)
        with patch.object(stock, "render_one", side_effect=self.render) as render:
            stock.build(self.journal, "fill", self.root/"retry")
            self.assertEqual([call.args[1] for call in render.call_args_list], ["shorts"])

    def test_phase_one_never_generates_buffer_extras(self):
        self.observe(100, 100, 100)
        self.fill()
        with patch.object(budget, "action_plan") as reserve:
            stock.build(self.journal, "refill", self.root/"refill")
            reserve.assert_not_called()
        self.assertEqual(cycle.inventory(self.journal), {"instagram": 1, "shorts": 1, "youtube": 0})
        self.assertNotEqual(self.journal["queues"]["instagram"][0]["artifact"],
                            self.journal["queues"]["shorts"][0]["artifact"])

    def test_parked_mixed_upload_cannot_recreate_an_uncertain_episode(self):
        self.journal["paused_jobs"] = [dict(destinations=["youtube", "instagram"])]
        self.fill()
        self.assertFalse(self.journal["queues"]["instagram"])
        self.assertEqual(len(self.journal["queues"]["shorts"]), 1)

    def test_full_reel_buffer_stops_at_seven(self):
        os.environ["PRODUCTION_PHASE"] = "PHASE_2"
        os.environ["ENABLE_YOUTUBE_SHORTS"] = "false"
        self.observe(100, 100, 100)
        with patch.object(stock, "render_one", side_effect=self.render), patch.object(stock, "remember_cast"):
            stock.build(self.journal, "refill", self.root/"refill")
        self.assertEqual(cycle.inventory(self.journal)["instagram"], 7)
        self.assertFalse(config.INSTAGRAM_SERIES_FILE.exists())

    def test_replenishment_caps_stock_and_does_not_touch_public_cursor(self):
        os.environ["PRODUCTION_PHASE"] = "PHASE_2"
        os.environ["ENABLE_INSTAGRAM_REELS"] = "false"
        self.observe(100, 100, 100)
        with patch.object(stock, "render_one", side_effect=self.render):
            stock.build(self.journal, "refill", self.root/"refill")
        self.assertEqual(cycle.inventory(self.journal)["shorts"], 5)
        self.assertFalse(config.INSTAGRAM_SERIES_FILE.exists())
        self.assertFalse(self.journal["queues"]["instagram"])

    def test_failed_reel_does_not_regenerate_or_block_approved_short(self):
        self.fill()
        for dest, role in stock.ROLES.items():
            entry = self.journal["queues"][dest][0]
            folder = self.root/entry["batch"]/entry["folder"]
            video = folder/(role+".mp4")
            video.write_bytes(role.encode())
            digest = delivery._fingerprint(video)
            scores = {k: dict(score=9, observation="reviewed") for k in DIMENSIONS}
            (folder/(role+".review.json")).write_text(json.dumps(dict(
                role=role, sha256=digest, status="APPROVED", scores=scores, defects=[])))
            package = dict(video_sha256=digest, series={"episode_title":"One"}, caption="One",
                           recommended_title="Short", description="facts", video_tags=["science"], category_id="27")
            seo = folder/(role+".seo.json")
            seo.write_text(json.dumps(package))
            plan = dict(brand_version=2, seo_version=1, render_review_version=1, errors=[], destinations=[dest])
            plan[role] = dict(sha256=digest, seo_sha256=delivery._fingerprint(seo),
                              cover_offset_ms=1000, **upload_fields(role, package))
            (folder/"plan.json").write_text(json.dumps(plan))
            entry.update(sha256=digest, plan_hash=delivery._fingerprint(folder/"plan.json"))
        self.journal["queues"]["instagram"][0]["season"] = dict(series_id="a", next_part_index=0, published=[])
        os.environ.pop("ZERO_BUDGET_SNAPSHOT")
        with patch.object(delivery, "YouTubeUploader") as yt, patch.object(stock, "render_one") as render, \
                patch.object(stock, "InstagramStoryEngine") as story, \
                patch.object(delivery, "send_reel", side_effect=[TimeoutError, "ig-id"]) as ig:
            story.return_value.load_state.return_value = None
            yt.return_value.upload_video.return_value = "short-id"
            stock.select(self.journal)
            with self.assertRaisesRegex(RuntimeError, "instagram"):
                stock.publish(self.journal)
            saved = delivery.read(delivery.JOURNAL)
            self.assertEqual(saved["cycle"]["pending_platforms"], ["instagram"])
            self.assertFalse(saved["queues"]["shorts"])
            story.return_value.mark_part_complete.assert_not_called()
            original = saved["cycle"]["cycle_id"]
            self.assertEqual(cycle.claim(saved, "2026-12-02", "12"), "done")
            self.assertEqual(cycle.claim(saved, "2026-12-03", "13"), "new")
            self.assertEqual(saved["cycle"]["cycle_id"], original)
            with patch.object(budget, "action_plan") as reserve:
                stock.build(saved, "fill", self.root/"retry")
                reserve.assert_not_called()
            stock.publish(saved)
            self.assertEqual(saved["cycle"]["publishing_status"], "COMPLETE")
            self.assertEqual(saved["last_completed"]["shorts"]["publication_id"], "short-id")
            self.assertEqual(saved["last_completed"]["instagram"]["quality"], "APPROVED")
            self.assertEqual(saved["cycle"]["last_successful_publication"]["ids"],
                             {"instagram": "ig-id", "shorts": "short-id"})
            self.assertEqual(ig.call_count, 2)
            story.return_value.mark_part_complete.assert_called_once()
            yt.return_value.upload_video.assert_called_once()
            render.assert_not_called()

    def test_preview_uses_approved_handoff_not_a_fake_publication(self):
        state = dict(series_id="a", next_part_index=0, published=[])
        entry = dict(season=state, series_id="a", part=1, handoff={"next_start": "at the door"})
        preview = stock.next_story({"queues": {"instagram": [entry]}})
        self.assertEqual(preview["next_part_index"], 1)
        self.assertEqual(preview["continuity_state"], entry["handoff"])
        self.assertEqual((state["next_part_index"], preview["published"]), (0, []))
        with self.assertRaisesRegex(ValueError, "Discontinuous"):
            stock.next_story({"queues": {"instagram": [dict(entry, part=2)]}})

    def test_disabled_quality_stage_and_paid_switch_block_admission(self):
        for name, value in (("ENABLE_AUTONOMOUS_QUALITY_REVIEW", "false"), ("ALLOW_PAID_FALLBACK", "true")):
            with patch.dict(os.environ, {name: value}), self.assertRaises(budget.BudgetHold):
                budget.action_plan("new", ["instagram"])

    def test_independent_flags_override_mode(self):
        with patch.dict(os.environ, ENABLE_YOUTUBE_SHORTS="false", ENABLE_YOUTUBE_LONG_VIDEO="true"):
            self.assertEqual(cycle.enabled_formats(), ["instagram", "youtube"])
        with patch.dict(os.environ, ENABLE_INSTAGRAM_REELS="false"):
            self.assertEqual(cycle.enabled_formats(), ["shorts"])

    def test_reply_and_pickup_keep_the_same_actor_and_model(self):
        recordings = []
        def record(actor, text, output, section, *, pickup=False):
            recordings.append((actor.voice, actor.model, pickup))
        with patch("natural_speech.GEMINI_API_KEY", "fixture"), patch("natural_speech.genai.Client"), \
                patch("natural_speech.GeminiNarrator.synthesize", record), \
                patch.object(TTSEngine, "_duration", return_value=1.25), \
                patch.dict(os.environ, GEMINI_TTS_MODEL=budget.VOICE):
            engine = TTSEngine(output_dir=self.root, purpose="story", expressive_voice="Sulafat", provider="gemini")
            tracks = engine.generate_scene_audio([
                {"sentences": ["The bell rang."]},
                {"sentences": ["Was that you?"], "reply": True},
                {"sentences": ["She looked up."]}], "story")
            engine.repair_chapter(tracks[1])
        self.assertEqual(recordings, [("Sulafat", budget.VOICE, False), ("Charon", budget.VOICE, False),
                                      ("Sulafat", budget.VOICE, False), ("Charon", budget.VOICE, True)])
