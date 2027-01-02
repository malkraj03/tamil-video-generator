"""Offline slot/restart contracts. No publication API or workflow dispatch."""
import base64
import json
import os
import sys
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


class StudioCalendarTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, STUDIO_MODE="local", PRODUCTION_PHASE="PHASE_3",
                                     ENABLE_INSTAGRAM_REELS="true", ENABLE_YOUTUBE_SHORTS="true",
                                     ENABLE_YOUTUBE_LONG_VIDEO="true", DRY_RUN="false"))

    def test_leap_month_restart_and_next_bundle(self):
        start = cycle.scheduled_time("2028-02-27")
        journal = {}
        releases = []
        for i in range(28):
            now = start + timedelta(days=i, minutes=7)
            day = now.date().isoformat()
            journal = json.loads(json.dumps(journal))
            before = json.dumps(journal)
            status = cycle.claim(journal, day, str(i), now=now)
            if status == "done":
                self.assertEqual(before, json.dumps(journal))
                releases.append("-")
                continue
            slot = journal["cycle"]["current_slot"]
            releases.append(slot)
            destinations = cycle.BUNDLES[slot]
            self.assertEqual(journal["cycle"]["destinations"], destinations)
            cycle.complete(journal, dict(destinations=destinations, receipts={k:dict(id=k) for k in destinations}))
            self.assertEqual(journal["cycle"]["next_bundle"], "B" if i%4==0 else "A")
            self.assertFalse(cycle.due(journal, now))
        self.assertEqual("".join(releases), "ABA-"*7)

    def test_delayed_and_disabled_work_never_moves_the_anchor(self):
        journal = {}
        cycle.claim(journal, "2027-01-01", "first")
        for day in (2,4,6):
            self.assertFalse(cycle.release_window(journal,cycle.scheduled_time(f"2027-01-0{day}")))
        self.assertTrue(cycle.release_window(journal,cycle.scheduled_time("2027-01-03")))
        journal["cycle"]["publishing_status"]="COMPLETE"
        self.assertEqual(cycle.claim(journal, "2027-01-03", "missed-documentary"),"new")
        self.assertEqual(journal["cycle"]["current_slot"],"A")
        journal["cycle"]["publishing_status"]="COMPLETE"
        with patch.dict(os.environ, ENABLE_YOUTUBE_LONG_VIDEO="false"):
            self.assertEqual(cycle.claim(journal, "2027-01-06", "disabled"),"done")
        self.assertEqual(cycle.claim(journal, "2027-01-10", "enabled"),"new")
        self.assertEqual(journal["cycle"]["current_slot"],"B")

    def test_long_only_and_pair_only(self):
        for pair,interval in ((True,2),(False,4)):
            with patch.dict(os.environ, ENABLE_INSTAGRAM_REELS=str(pair), ENABLE_YOUTUBE_SHORTS=str(pair),
                            ENABLE_YOUTUBE_LONG_VIDEO=str(not pair)):
                journal = {}
                cycle.claim(journal, "2027-01-01", "first")
                self.assertEqual(cycle.eligible_at(journal),cycle.scheduled_time(f"2027-01-0{1+interval}"))


class AlternateDayTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, ENABLE_INSTAGRAM_REELS="true", ENABLE_YOUTUBE_SHORTS="true",
                                    ENABLE_YOUTUBE_LONG_VIDEO="false", CONTENT_MODE="SHORT_FORM_ONLY"))
        os.environ.pop("PRODUCTION_PHASE", None)

    def test_default_interval_across_month_leap_day_and_year_boundaries(self):
        for first, next_day in (("2026-01-31", "2026-02-02"), ("2028-02-28", "2028-03-01"),
                                ("2026-12-31", "2027-01-02")):
            with self.subTest(first=first):
                state = {}
                start = cycle.scheduled_time(first)
                self.assertEqual(cycle.claim(state, first, "1"), "new")
                self.assertEqual(state["next_eligible_execution"], f"{next_day}T15:30:00+05:30")
                self.assertEqual(state["cycle"]["destinations"], ["instagram", "shorts"])
                cycle.complete(state, {"destinations": cycle.BUNDLES["A"],
                                       "receipts": {d: {"id": d} for d in cycle.BUNDLES["A"]}})
                restarted = json.loads(json.dumps(state))
                self.assertEqual(cycle.claim(restarted, first, "duplicate"), "done")
                self.assertEqual(cycle.claim(restarted, (start + timedelta(days=1)).date().isoformat(), "2"), "done")
                self.assertEqual(state, restarted)
                self.assertEqual(cycle.claim(restarted, next_day, "3"), "new")
                self.assertNotEqual(state["cycle"]["cycle_id"], restarted["cycle"]["cycle_id"])

    def test_runner_delay_does_not_shorten_interval_or_reset_on_duplicate(self):
        start = datetime.fromisoformat("2026-04-30T10:06:10+00:00")
        state = {}
        cycle.claim(state, "2026-04-30", "1", now=start)
        self.assertEqual(state["last_production_execution"], "2026-04-30T15:36:10+05:30")
        self.assertEqual(state["next_eligible_execution"], "2026-05-02T15:36:10+05:30")
        self.assertEqual(cycle.claim(state, "2026-05-02", "2", now=start+timedelta(hours=48, seconds=-1)), "done")
        self.assertEqual(cycle.claim(state, "2026-05-02", "3", now=start+timedelta(hours=48)), "new")
        self.assertEqual(state["cycle"]["cycle_id"], "slot-0-2026-04-30")

    def test_off_day_stops_before_providers_or_state_writes(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        journal = {}
        cycle.claim(journal, "2026-12-01", "first")
        path = root/"delivery.json"
        path.write_text(json.dumps(journal))
        now = cycle.scheduled_time("2026-12-02")
        self.assertFalse(cycle.check_schedule(journal, now, now, False))
        self.assertFalse(cycle.check_schedule(journal, now, now, True))
        with patch.object(cycle, "STATE_DIR", root), patch.object(sys, "argv", ["daily_cycle.py", "plan"]), \
                patch.dict(os.environ, RUN_CREATED_AT=now.isoformat(), DRY_RUN="false",
                           GITHUB_OUTPUT=str(root/"out"), PRODUCTION_PHASE="PHASE_3"), \
                patch.object(cycle, "datetime", wraps=datetime) as dt, patch.object(cycle, "save") as save, \
                patch.object(budget, "documentary_ready") as check, patch.object(budget, "admit") as reserve, \
                patch.object(GeminiNarrator, "synthesize") as speech, patch("gemini_engine._generate_with_retry") as llm:
            dt.now.return_value = now
            cycle.cli()
            self.assertEqual((root/"out").read_text(), "mode=done\n")
            for action in (save, check, reserve, speech, llm):
                action.assert_not_called()

    def test_legacy_state_and_explicit_phase_changes(self):
        self.assertFalse(cycle.due({"last_daily_slot":"2026-12-01"}, cycle.scheduled_time("2026-12-02")))
        state = {}
        cycle.claim(state, "2026-12-01", "1")
        os.environ["PRODUCTION_PHASE"] = "PHASE_2"
        self.assertNotIn("youtube", cycle.enabled_formats())
        self.assertEqual(cycle.claim(state, "2026-12-02", "2"), "done")
        self.assertEqual(cycle.claim(state, "2026-12-03", "3"), "new")
        self.assertEqual(cycle.claim(state, "2026-12-04", "4"), "new")
        os.environ["PRODUCTION_PHASE"] = "PHASE_3"
        self.assertNotIn("youtube", cycle.enabled_formats())
        os.environ["ENABLE_YOUTUBE_LONG_VIDEO"] = "true"
        self.assertIn("youtube", cycle.enabled_formats())
        os.environ["PRODUCTION_PHASE"] = "automatic"
        with self.assertRaises(ValueError):
            cycle.enabled_formats()

    def test_all_switch_combinations_control_calendar_without_mode_changes(self):
        switches = ("ENABLE_INSTAGRAM_REELS", "ENABLE_YOUTUBE_SHORTS", "ENABLE_YOUTUBE_LONG_VIDEO")
        for mask in range(8):
            with self.subTest(mask=mask):
                for i, key in enumerate(switches):
                    os.environ[key] = "true" if mask & (1 << i) else "false"
                state = {}
                expected = [d for i, d in enumerate(("instagram", "shorts", "youtube")) if mask & (1 << i)]
                self.assertEqual(cycle.enabled_formats(), expected)
                result = cycle.claim(state, "2026-12-01", "1")
                if not expected:
                    self.assertEqual((result, state), ("done", {}))
                    continue
                current = state["cycle"]
                self.assertEqual(current["destinations"], [d for d in expected if d != "youtube"] or ["youtube"])
                self.assertEqual(state["next_eligible_execution"], "2026-12-03T15:30:00+05:30")
                cycle.complete(state, dict(destinations=current["destinations"],
                                           receipts={d: {"id": d} for d in current["destinations"]}))
                cycle.claim(state, "2026-12-03", "2")
                self.assertEqual(state["cycle"]["destinations"], ["youtube"] if mask & 4 else expected)

    def test_disabling_only_pending_platform_does_not_stall_other_queue(self):
        state = {}
        cycle.claim(state, "2026-12-01", "1")
        state["cycle"].update(inventory_mode=True, publishing_status="PARTIAL",
                              completed_platforms=["shorts"], pending_platforms=["instagram"],
                              receipts={"shorts": {"id": "confirmed"}})
        entry = {"artifact": "original", "receipts": {"instagram": {"status": "publishing"}}}
        state["queues"] = {"instagram": [entry]}
        os.environ["ENABLE_INSTAGRAM_REELS"] = "false"
        cycle.claim(state, "2026-12-03", "2")
        self.assertEqual(state["cycle"]["destinations"], ["shorts"])
        self.assertEqual(state["paused_inventory"][0]["receipts"]["shorts"]["id"], "confirmed")
        self.assertEqual(state["queues"]["instagram"][0]["receipts"]["instagram"]["status"], "publishing")


class CycleTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, ENABLE_SHORTS_REELS="true", ENABLE_YOUTUBE_LONG="true",
                                     PRODUCTION_PHASE="PHASE_3"))
        for key in ("ENABLE_INSTAGRAM_REELS", "ENABLE_YOUTUBE_SHORTS", "ENABLE_YOUTUBE_LONG_VIDEO", "CONTENT_MODE"):
            os.environ.pop(key, None)

    def test_phase_three_repeats_vertical_pair_then_resumes_alternation(self):
        del os.environ["ENABLE_SHORTS_REELS"], os.environ["ENABLE_YOUTUBE_LONG"]
        state = {}
        for day in ("2026-12-01", "2026-12-02"):
            self.assertEqual(cycle.claim(state, day, day), "new")
            self.assertEqual(state["cycle"]["pending_platforms"], ["instagram", "shorts"])
            cycle.complete(state, {"destinations": cycle.BUNDLES["A"],
                                   "receipts": {d: {"id": d + day} for d in cycle.BUNDLES["A"]}})
            self.assertEqual(state["cycle"]["next_bundle"], "A")
        os.environ["ENABLE_YOUTUBE_LONG"] = "true"
        cycle.claim(state, "2026-12-03", "3")
        self.assertEqual(state["cycle"]["current_slot"], "B")

    def test_long_only_pause_and_disabled_pending_receipts(self):
        state = {}
        os.environ["ENABLE_SHORTS_REELS"] = "false"
        cycle.claim(state, "2026-12-01", "1")
        self.assertEqual(state["cycle"]["pending_platforms"], ["youtube"])
        state["pending"] = {"destinations": ["youtube"], "receipts": {"youtube": {"status": "publishing"}}}
        saved = json.loads(json.dumps(state))
        os.environ["ENABLE_YOUTUBE_LONG"] = "false"
        self.assertEqual(cycle.claim(state, "2026-12-02", "2"), "done")
        os.environ["ENABLE_SHORTS_REELS"] = "true"
        self.assertEqual(cycle.claim(state, "2026-12-02", "3"), "new")
        self.assertEqual(state["paused_jobs"][0]["status"], "PAUSED_BY_FEATURE_FLAG")
        self.assertEqual(state["paused_jobs"][0]["state"]["pending"], saved["pending"])
        self.assertEqual(state["cycle"]["current_slot"], "A")
        cycle.complete(state, {"destinations": cycle.BUNDLES["A"],
                               "receipts": {d: {"id": d} for d in cycle.BUNDLES["A"]}})
        os.environ["ENABLE_YOUTUBE_LONG_VIDEO"] = "true"
        self.assertEqual(cycle.claim(state, "2026-12-03", "4"), "resume")
        self.assertEqual(state["pending"], saved["pending"])
        self.assertEqual(state["cycle"]["cycle_id"], saved["cycle"]["cycle_id"])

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
