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
        self.playback = self.enterContext(patch("hosted_pilot.playback_proxies", return_value={"stereo": {}}))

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
            for lang in ("ta", "en"):
                path.with_suffix(f".{lang}.srt").write_text(lang)
            for line in lines:
                self.assertEqual(narrator(line), self.clip)
            return path, [(None, 0, 1, line) for line in lines]

        self.render.side_effect = render
        report = self.run_private()
        self.assertEqual(self.voice.call_count, len(lines)-2)
        self.assertEqual(report["shots"], 22)
        self.assertFalse(report["release_eligible"])
        self.inspect.assert_called_once()
        self.playback.assert_called_once()
        self.assertNotEqual(report["captions"]["ta"], report["captions"]["en"])
        self.assertFalse(self.inspect.call_args.args[0].exists())

    def test_new_runner_restores_only_authenticated_same_revision_takes(self):
        objects = {}
        remote = Mock()
        remote.lookup.side_effect = objects.get
        remote.save.side_effect = objects.__setitem__
        with tempfile.TemporaryDirectory() as first:
            cache = pilot.Recordings(Path(first), self.cipher, "rev", "pilot", remote)
            cache.take(1, "மணி", self.voice)
        fresh = pilot.Recordings(self.root, self.cipher, "rev", "pilot", remote)
        self.assertEqual(fresh.take(1, "மணி", self.voice), self.clip)
        self.voice.assert_called_once()
        self.assertNotIn(b"RIFF", next(iter(objects.values())))
        remote.lookup.side_effect = None
        remote.lookup.return_value = next(iter(objects.values()))
        with self.assertRaisesRegex(ValueError, "Stale"):
            fresh.take(2, "மணி", self.voice)
        self.assertFalse((self.root / "2.enc").exists())

    def test_private_take_limits_and_ambiguous_refs_stop_before_write(self):
        with patch("hosted_pilot._client") as client, patch("hosted_pilot.store") as store:
            remote = pilot.PrivateTakes("settings")
            item = dict(Key="v1/pilot-old.json/data", Size=24*1024**2)
            client.return_value.list_objects_v2.return_value = dict(IsTruncated=False, Contents=[item, item])
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                remote.lookup(b"key")
            with self.assertRaisesRegex(ValueError, "storage limit"):
                remote.save(b"key", b"token")
            store.assert_not_called()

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
