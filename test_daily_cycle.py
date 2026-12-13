"""Offline slot/restart contracts. No publication API or workflow dispatch."""
import base64
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from pydub.generators import Sine

import daily_cycle as cycle
import production_budget as budget
from natural_speech import GeminiNarrator
import daily_delivery as delivery


class CycleTests(unittest.TestCase):
    def test_frozen_day_a_partial_publish_restart_never_reposts_confirmed_platform(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("model_routing.STATE_DIR", root))
        self.enterContext(patch.object(delivery, "BUNDLE", root))
        self.enterContext(patch.object(delivery, "JOURNAL", root/"journal.json"))
        self.enterContext(patch.dict(os.environ, AUTOMATION_STATE_GIT=""))
        journal = {}
        cycle.claim(journal, "2026-12-01", "first")
        plan = dict(day="2026-12-01", cycle_id=journal["cycle"]["cycle_id"], errors=[],
                    brand_version=2, render_review_version=1, seo_version=1)
        for role in ("short", "vertical"):
            p = root/(role+".mp4")
            p.write_bytes(role.encode())
            plan[role] = dict(sha256=delivery._fingerprint(p), title=role, description=role)
        yt = self.enterContext(patch.object(delivery, "YouTubeUploader"))
        ig = self.enterContext(patch.object(delivery, "send_reel", side_effect=[None, "reel-id"]))
        yt.return_value.upload_video.return_value = "short-id"
        args = ("artifact", "first", cycle.BUNDLES["A"])
        with self.assertRaises(FileNotFoundError):
            delivery.deliver(plan, dict(journal), *args, freeze_only=True)
        with patch.object(delivery, "approved_hash", side_effect=lambda p,r: p[r]["sha256"]):
            delivery.deliver(plan, journal, *args, freeze_only=True)
            yt.assert_not_called()
            ig.assert_not_called()
            self.assertEqual(cycle.inventory(journal), {"instagram":1, "shorts":1, "youtube":0})
            with self.assertRaisesRegex(RuntimeError, "Incomplete destinations"):
                delivery.deliver(plan, journal, *args)
            restored = delivery.read(delivery.JOURNAL)
            self.assertEqual(restored["cycle"]["pending_platforms"], ["instagram"])
            self.assertEqual(cycle.claim(restored, "2026-12-02", "second"), "resume")
            delivery.deliver(plan, restored, *args)
            yt.return_value.upload_video.assert_called_once()
            self.assertEqual(ig.call_count, 2)
            self.assertEqual(restored["cycle"]["next_bundle"], "B")
            self.assertEqual(sum(cycle.inventory(restored).values()), 0)

    def test_schedule_has_one_local_trigger_and_staging_gate(self):
        workflow = Path(__file__).with_name(".github").joinpath("workflows/generate_video.yml").read_text()
        schedule = workflow.split("  schedule:\n", 1)[1].split("  workflow_dispatch:", 1)[0]
        self.assertEqual(schedule.strip(), "- cron: '30 15 * * *'\n      timezone: Asia/Kolkata")
        self.assertIn("vars.ENABLE_VALIDATED_PRODUCTION == 'true'", workflow)
        self.assertIn("group: daily-media-delivery", workflow)

    def test_restart_partial_confirmation_duplicate_day_and_next_slot(self):
        state = {}
        self.assertEqual(cycle.claim(state, "2026-12-01", "1"), "new")
        a = state["cycle"]["cycle_id"]
        pending = {"destinations": ["instagram", "shorts"], "receipts": {"shorts": {"id": "short"}}}
        state["pending"] = pending
        with self.assertRaises(ValueError):
            cycle.complete(state, pending)
        self.assertEqual(state["cycle"]["pending_platforms"], ["instagram"])
        state = json.loads(json.dumps(state))
        self.assertEqual(cycle.claim(state, "2026-12-01", "duplicate"), "done")
        self.assertEqual(cycle.claim(state, "2026-12-02", "2"), "resume")
        self.assertEqual(state["cycle"]["cycle_id"], a)
        state["pending"]["receipts"]["instagram"] = {"id":"reel"}
        cycle.complete(state, state.pop("pending"))
        self.assertEqual(cycle.claim(state, "2026-12-03", "3"), "new")
        self.assertEqual(state["cycle"]["current_slot"], "B")
        self.assertEqual(cycle.claim(state, "2026-12-02", "late"), "done")
        cycle.complete(state, {"destinations":["youtube"], "receipts":{"youtube":{"id":"film"}}})
        cycle.claim(state, "2026-12-04", "4")
        self.assertEqual((state["cycle"]["cycle_index"], state["cycle"]["current_slot"]), (2, "A"))
        self.assertEqual(state["cycle"]["next_scheduled_execution"], "2026-12-05T15:30:00+05:30")

    def test_quota_wait_and_legacy_migration_do_not_consume_a_slot(self):
        journal = {"preparing":{"destinations":["youtube"]}}
        cycle.claim(journal, "2026-12-01", "old")
        self.assertNotIn("cycle", journal)
        journal.pop("preparing")
        cycle.claim(journal, "2026-12-02", "new")
        first = journal["cycle"]["cycle_id"]
        journal["cycle"]["production_status"] = "WAITING_FOR_QUOTA"
        cycle.claim(journal, "2026-12-03", "retry")
        self.assertEqual(journal["cycle"]["cycle_id"], first)
        self.assertEqual(journal["cycle"]["next_bundle"], "A")

    def test_two_window_voice_tranche_reuses_real_cached_audio_without_new_request(self):
        import hashlib
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("model_routing.STATE_DIR", root))
        self.enterContext(patch.dict(os.environ, FREE_TIER_ONLY="true", GITHUB_ACTIONS="false", DRY_RUN="false",
            GEMINI_API_KEY="fixture", AUTOMATION_STATE_GIT="", QUOTA_STATE_GIT="", BUDGET_WORKER_ID="first",
            PRODUCTION_FORMAT="youtube", TTS_RECOVERY_HEADROOM="1", MODEL_FALLBACK_DAYS="0"))
        self.enterContext(patch("natural_speech.GEMINI_API_KEY", "fixture"))
        api = self.enterContext(patch("natural_speech.genai.Client"))
        buf = BytesIO()
        Sine(490).to_audio_segment(duration=550).export(buf, format="wav")
        api.return_value.interactions.create.return_value.output_audio.data = base64.b64encode(buf.getvalue())
        for index, run in enumerate(("first", "second")):
            stamp = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)+timedelta(days=index)
            observe = dict(key_sha256=hashlib.sha256(b"fixture").hexdigest(), environment="production",
                verified_at=stamp.isoformat(), billing="unbilled", dedicated_project=True, no_paid_overages=True,
                source="Google AI Studio", models={m:dict(free=True, rpm=3, rpd=30, tpm=100000,
                    max_input_tokens=90000, remaining=2 if m == budget.VOICE else 30) for m in budget.COSTS["youtube"]})
            with patch.dict(os.environ, BUDGET_WORKER_ID=run, ZERO_BUDGET_SNAPSHOT=json.dumps(observe)), \
                    patch("production_budget.time.time", return_value=stamp.timestamp()):
                self.assertEqual(budget.admit(["youtube"], require_all=True, cycle=True), ["youtube"])
                narrator = GeminiNarrator(budget.VOICE, "Sulafat", root/"immutable-speech")
                narrator.synthesize("First recorded chapter", root/"first.wav", "Hook")
                if index == 0:
                    with self.assertRaises(budget.BudgetHold):
                        narrator.synthesize("Second recorded chapter", root/"second.wav", "Deep Dive")
                    self.assertEqual(api.return_value.interactions.create.call_count, 1)
                else:
                    narrator.synthesize("Second recorded chapter", root/"second.wav", "Deep Dive")
                    self.assertEqual(api.return_value.interactions.create.call_count, 2)
                budget.finish("youtube", "WAITING_FOR_QUOTA" if index == 0 else "APPROVED")
        self.assertEqual((root/"first.wav").read_bytes(), buf.getvalue())
        self.assertTrue(all(call.kwargs["model"] == budget.VOICE for call in api.return_value.interactions.create.call_args_list))
