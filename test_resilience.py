"""Offline failure injection; never dispatch a workflow or contact a platform."""
import errno
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from resilience import Manager, StoreUnavailable, WaitingForProvider, classify


def http(code, headers=None):
    exc = RuntimeError("private request must not be checkpointed")
    exc.response = SimpleNamespace(status_code=code, headers=headers or {})
    return exc


class CircuitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.clock = Mock(return_value=1000)
        self.manager = Manager(self.root, self.clock, Mock())

    def record(self):
        return json.loads(self.manager.path.read_text())["providers"]["video/primary"]

    def run_routes(self, op):
        return self.manager.run("video", ["primary", "backup"], "primary", op)

    def test_quota_restart_single_probe_and_recovery(self):
        op = Mock(side_effect=[http(429, {"Retry-After": "3600"}), "clip"])
        self.assertEqual(self.run_routes(op), "clip")
        self.assertEqual(self.record()["next_attempt"], 4600)
        self.assertNotIn("private request", self.manager.path.read_text())
        self.manager = Manager(self.root, self.clock, Mock())
        op = Mock(return_value="backup")
        self.run_routes(op)
        op.assert_called_once_with("backup")
        self.clock.return_value = 4601
        ticket = self.manager.admit("video/primary", True)
        self.assertIsNone(Manager(self.root, self.clock).admit("video/primary", True))
        self.manager.finish("video/primary", ticket)
        self.assertEqual(self.record()["circuit"], "HALF_OPEN")
        self.run_routes(Mock(return_value="recovered"))
        self.assertEqual(self.record()["circuit"], "CLOSED")

    def test_gemini_retry_after_reenters_through_probe(self):
        model = "gemini-flash"
        def advance(seconds):
            self.clock.return_value += seconds
        self.manager.sleep.side_effect = advance
        op = Mock(side_effect=[http(503, {"Retry-After": "420"}), "approved"])
        self.assertEqual(self.manager.run("text", [model], model, op, attempts=2), "approved")
        self.manager.sleep.assert_called_once_with(420)
        with self.manager.transaction() as state:
            self.assertEqual(state["providers"]["text/"+model]["circuit"], "HALF_OPEN")

    def test_gemini_long_cooldown_stays_open(self):
        model = "gemini-flash"
        op = Mock(side_effect=http(503, {"Retry-After": "900"}))
        with self.assertRaises(WaitingForProvider):
            self.manager.run("text", [model], model, op)
        self.manager.sleep.assert_not_called()
        op.assert_called_once_with(model)
        self.assertIsNone(self.manager.admit("text/"+model, True))

    def test_expired_worker_lease_cannot_close_failed_probe(self):
        self.run_routes(Mock(side_effect=[http(429), "backup"]))
        self.clock.return_value = self.record()["next_attempt"] + 1
        lost = self.manager.admit("video/primary", True)
        self.clock.return_value += 901
        retry = self.manager.admit("video/primary", True)
        self.manager.finish("video/primary", retry, ("transient", 503, 0))
        self.manager.finish("video/primary", lost)
        self.assertEqual(self.record()["circuit"], "OPEN")
        self.assertGreaterEqual(self.record()["next_attempt"] - self.clock(), 600)

    def test_all_down_and_stage_isolation(self):
        op = Mock(side_effect=http(500))
        with self.assertRaises(WaitingForProvider):
            self.run_routes(op)
        self.assertEqual(op.call_count, 6)
        with self.assertRaises(WaitingForProvider):
            self.run_routes(op)
        self.assertEqual(op.call_count, 6)
        self.assertEqual(self.manager.run("speech", ["primary"], "primary", lambda _: "audio"), "audio")

    def test_bad_input_does_not_trip_auth_does(self):
        self.run_routes(Mock(side_effect=[ValueError("wrong format"), "valid"]))
        self.assertEqual(self.record()["circuit"], "CLOSED")
        self.run_routes(Mock(side_effect=[http(401), "valid"]))
        self.assertEqual(self.record()["circuit"], "BLOCKED")
        self.clock.return_value += 86400
        self.assertIsNone(self.manager.admit("video/primary", True))

    def test_emergency_and_store_failure_are_fail_closed(self):
        with self.manager.transaction() as state:
            state["flags"]["emergency_shutdown"] = True
        op = Mock()
        with self.assertRaises(WaitingForProvider):
            self.run_routes(op)
        self.manager.path.write_text("{")
        with self.assertRaises(StoreUnavailable):
            self.run_routes(op)
        op.assert_not_called()

    def test_disk_full_is_not_retried_or_routed(self):
        op = Mock(side_effect=OSError(errno.ENOSPC, "full"))
        with self.assertRaises(OSError):
            self.run_routes(op)
        self.assertEqual(op.call_count, 1)
        with patch("resilience.save", side_effect=OSError(errno.ENOSPC, "full")):
            with self.assertRaises(StoreUnavailable):
                self.manager.run("new", ["p"], "p", op)
        self.assertEqual(op.call_count, 1)

    def test_retry_after_http_date_and_billing(self):
        self.assertEqual(classify(http(429, {"Retry-After": "Thu, 01 Jan 1970 01:00:00 GMT"}), 1000),
                         ("rate_limit", 429, 2600))
        self.assertEqual(classify(http(402), 0)[0], "billing")
        exc = http(429, {"Retry-After": "45"})
        exc.args = ("Check your plan and billing details. Requests per minute exceeded.",)
        self.assertEqual(classify(exc, 0), ("rate_limit", 429, 45))
        exc.args = ("Billing is disabled for this project.",)
        self.assertEqual(classify(exc, 0)[0], "billing")

    def test_disabled_fallback_and_recovery_survive_restart(self):
        with self.manager.transaction() as state:
            state["flags"].update(automatic_fallback=False, automatic_recovery=False)
        op = Mock(side_effect=http(429))
        with self.assertRaises(WaitingForProvider):
            self.run_routes(op)
        op.assert_called_once_with("primary")
        self.clock.return_value += 86400
        with self.assertRaises(WaitingForProvider):
            self.run_routes(op)
        self.assertEqual(op.call_count, 1)

    def test_stale_success_after_remote_checkpoint_failure_fails_closed(self):
        from daily_state import save
        def unconfirmed(path, data):
            save(path, data)
            raise RuntimeError("remote unavailable")
        op = Mock()
        with patch("resilience.save", side_effect=unconfirmed), self.assertRaises(StoreUnavailable):
            self.run_routes(op)
        with self.assertRaises(StoreUnavailable):
            self.run_routes(op)
        op.assert_not_called()
