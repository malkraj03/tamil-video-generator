import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet, InvalidToken
from pydub import AudioSegment

import hosted_pilot as pilot
from creative_rehearsal import CRITERIA, review_pilot
from resilience import RejectedOutput


class HostedPilotTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cipher = Fernet(Fernet.generate_key())
        self.editor = Mock()
        self.editor.generate.return_value = json.dumps(dict(
            scores=dict.fromkeys(CRITERIA, 10), warnings=[], fixes=[], unsupported_claims=[]))
        self.env = dict(DRY_RUN="true", STUDIO_MODE="local", GITHUB_SHA="a"*40, ADA_RESULT="passed",
                        PILOT_DIGEST=review_pilot(self.editor))
        self.voice = self.enterContext(patch("hosted_pilot.TamilVoice")).return_value
        self.voice.holds = []
        self.clip = AudioSegment.silent(duration=600, frame_rate=24000)
        self.voice.return_value = self.clip
        self.render = self.enterContext(patch("hosted_pilot.render"))
        self.inspect = self.enterContext(patch("hosted_pilot.inspect_preview"))

    def run_private(self, **changes):
        return pilot.rehearse(self.root, self.root, dict(self.env, **changes), self.cipher)

    def test_missing_mismatched_and_live_authority_stop_before_synthesis(self):
        for changes in (dict(DRY_RUN="false"), dict(ADA_RESULT=""), dict(PILOT_DIGEST="b"*64),
                        dict(ENABLE_AUTONOMOUS_PUBLISHING="true"), dict(CLOUD_PUBLISH="true")):
            with self.assertRaises(ValueError):
                self.run_private(**changes)
        self.voice.assert_not_called()
        self.render.assert_not_called()
        self.editor.generate.return_value = json.dumps(dict(
            scores=dict.fromkeys(CRITERIA, 10), warnings=[], fixes=["continuity"], unsupported_claims=[]))
        with self.assertRaises(RejectedOutput):
            review_pilot(self.editor)

    def test_veto_never_reaches_render_or_checkpoint(self):
        self.voice.holds = [1]
        with self.assertRaisesRegex(ValueError, "Speech held"):
            self.run_private()
        self.assertFalse(list(self.root.iterdir()))
        self.render.assert_not_called()

    def test_restart_reuses_verified_takes_and_checks_every_line(self):
        self.voice.side_effect = [self.clip, self.clip, InterruptedError()]
        with self.assertRaises(InterruptedError):
            self.run_private()
        self.assertEqual(len(list(self.root.glob("*.enc"))), 2)
        self.voice.reset_mock(side_effect=True)
        lines = pilot.dialogue(pilot.first_season.pilot())

        def render(*, preview, narrator):
            path = preview / "fixture.mp4"
            path.write_bytes(b"not a real film")
            for line in lines:
                self.assertEqual(narrator(line), self.clip)
            return path, [(None, 0, 1, line) for line in lines]

        self.render.side_effect = render
        report = self.run_private()
        self.assertEqual(self.voice.call_count, len(lines)-2)
        self.assertEqual(report["shots"], 22)
        self.assertFalse(report["release_eligible"])
        self.inspect.assert_called_once()
        self.assertFalse(self.inspect.call_args.args[0].exists())

    def test_changed_revision_corrupt_or_swapped_recording_stops_recovery(self):
        self.voice.side_effect = [self.clip, self.clip, InterruptedError()]
        with self.assertRaises(InterruptedError):
            self.run_private()
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.run_private(GITHUB_SHA="b"*40)
        first = self.root / "1.enc"
        first.write_bytes((self.root / "2.enc").read_bytes())
        with self.assertRaisesRegex(ValueError, "reordered"):
            self.run_private()
        first.write_bytes(b"corrupt")
        with self.assertRaises(InvalidToken):
            self.run_private()
        self.render.assert_not_called()
