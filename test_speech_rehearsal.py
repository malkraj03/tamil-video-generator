import base64
import io
import json
import os
import runpy
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from cryptography.fernet import InvalidToken

import speech_diagnostics
import speech_rehearsal as trial


def recording(peak=4000):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(np.full(16000, peak, dtype="<i2").tobytes())
    return base64.b64encode(stream.getvalue()).decode()


class SpeechRehearsalTests(unittest.TestCase):
    def test_boundary_and_negation_diagnostics_never_relax_matching(self):
        for heard, issue in (("யாரும்இல்லை", "word boundaries"), ("யாரும்", "possible negation change")):
            item = trial.assess("யாரும் இல்லை", recording(), [dict(start=0, end=1, text=heard)])
            self.assertFalse(item["matched"])
            self.assertIn(issue, item["issues"])
            self.assertTrue(item["edits"]["Whisper"])
            self.assertNotIn("யாரும்", str(item["edits"]))

    def test_second_opinion_is_blind_and_cannot_approve(self):
        text = trial.CASES["measurement"][0]
        heard = text.replace("பன்னிரண்டு", "22")
        item = trial.assess(text, recording(), [dict(start=0, end=1, text=heard)])
        reader = Mock(return_value=text)
        result = speech_diagnostics.diagnose(text, item, reader)
        reader.assert_called_once_with(item["wav"])
        self.assertIn("second ASR numbers match", result)
        self.assertIn("Whisper differs", result)
        self.assertFalse(item["matched"])
        reader.return_value = heard
        self.assertIn("same mismatch", speech_diagnostics.diagnose(text, item, reader))
        self.assertNotIn("22", speech_diagnostics.diagnose(text, item, reader))
        with self.assertRaisesRegex(ValueError, "digest"):
            speech_diagnostics.diagnose(text, dict(item, sha256="bad"), reader)

    def test_mixed_script_does_not_use_tamil_only_recognizer(self):
        text = trial.CASES["mixed"][0]
        heard = text.replace("audio file", "ஆடியோ ஃபைல்")
        item = trial.assess(text, recording(), [dict(start=0, end=1, text=heard)])
        reader = Mock()
        result = speech_diagnostics.diagnose(text, item, reader)
        reader.assert_not_called()
        self.assertIn("possible Tamil transliteration", result)
        self.assertFalse(item["matched"])

    def test_archived_diagnostics_show_reasons_without_private_text(self):
        def sample(case, heard, peak=4000):
            return trial.assess(trial.CASES[case][0], recording(peak),
                                [dict(start=0, end=2, text=heard)])
        cases = dict(measurement=sample("measurement", "22 private"),
                     story=sample("story", trial.CASES["story"][0]),
                     mixed=sample("mixed", "private", -32768))
        report = dict(kind="speech-test-only", revision="test", cases=cases)
        with patch.dict(os.environ, STATE_ENCRYPTION_KEY="test"), \
                patch.object(speech_diagnostics, "decrypt_snapshot", return_value=json.dumps(report)):
            output = speech_diagnostics.summary("a"*64, "test")
            self.assertIn("number mismatch", output)
            self.assertIn("timing check failed (inferred)", output)
            self.assertIn("peak at PCM limit", output)
            self.assertNotIn("private", output)
            self.assertNotIn("மீனா", output)
            with self.assertRaises(ValueError):
                speech_diagnostics.summary("a"*64, "wrong")

    def test_exact_numbers_negation_and_audio_required(self):
        text = "பன்னிரண்டு கிணறுகள் இல்லை."
        cue = dict(text="12 கிணறுகள் இல்லை", start=0, end=1)
        self.assertTrue(trial.assess(text, recording(), [cue])["matched"])
        for change in (dict(text="22 கிணறுகள் இல்லை"), dict(text="12 கிணறுகள்"), dict(end=2)):
            self.assertFalse(trial.assess(text, recording(), [dict(cue, **change)])["matched"])
        for peak in (0, -32768, 32767):
            self.assertFalse(trial.assess(text, recording(peak), [cue])["matched"])

    def test_only_recording_goes_to_blind_recognizer(self):
        with patch.dict(os.environ, STUDIO_SPEECH_PYTHON="tts", STUDIO_ASR_PYTHON="asr", GITHUB_SHA="test"), \
                patch.object(trial, "second_reading", return_value=""), \
                patch.object(trial, "worker", side_effect=[recording(), "[]"] * (2*len(trial.CASES))) as worker:
            report = trial.rehearse("Jaya")
        self.assertTrue(all(not row["matched"] for row in report["cases"].values()))
        self.assertEqual(worker.call_count, 4*len(trial.CASES))
        for call in worker.call_args_list[1::2]:
            self.assertEqual(set(call.kwargs), {"role", "model", "audio"})

    def test_repair_only_failed_clip_without_changing_text_or_voice(self):
        def transcript(text):
            return json.dumps([dict(start=0, end=1, text=text)])
        measurement, story, mixed = [v[0] for v in trial.CASES.values()]
        takes = [recording(), transcript(measurement), recording(), transcript(measurement),
                 recording(), transcript(story), recording(), transcript(mixed)]
        with patch.dict(os.environ, STUDIO_SPEECH_PYTHON="tts", STUDIO_ASR_PYTHON="asr", GITHUB_SHA="test"), \
                patch.object(trial, "second_reading", side_effect=["22", measurement, story]), \
                patch.object(trial, "worker", side_effect=takes) as worker:
            report = trial.rehearse("Kavitha")
        calls = [call.kwargs for call in worker.call_args_list[::2]]
        self.assertEqual([c["text"] for c in calls], [measurement, measurement, story, mixed])
        self.assertTrue(all(c["speaker"] == "Kavitha" for c in calls))
        self.assertNotEqual(calls[0]["style"], calls[1]["style"])
        self.assertIn("ASR disagreement", report["cases"]["measurement"]["attempts"][0]["issues"])
        self.assertTrue(all(c["matched"] for c in report["cases"].values()))

    def test_missing_second_voice_preserves_first_without_passing(self):
        report = dict(kind="speech-test-only", speaker="Jaya", revision="test",
                      cases={case: dict(matched=True, attempts=[{}]) for case in trial.CASES})
        with tempfile.TemporaryDirectory() as root:
            prefix = str(Path(root) / "trial-")
            summary = Path(root) / "summary"
            Path(prefix + "Jaya").write_text(json.dumps(report))
            with patch.dict(os.environ, SPEECH_REPORT=prefix, GITHUB_SHA="test",
                            GITHUB_STEP_SUMMARY=str(summary), STATE_ENCRYPTION_KEY="test"), \
                    patch.object(sys, "argv", ["speech_rehearsal.py", "archive"]), \
                    patch.object(sys, "stdout", new_callable=io.StringIO), \
                    patch("checkpoint_storage.store", return_value=trial.PREFIX + b"a"*64) as put, \
                    self.assertRaisesRegex(SystemExit, "Kavitha"):
                runpy.run_module("speech_rehearsal", run_name="__main__")
            put.assert_called_once()
            self.assertIn("a"*64, summary.read_text())

    def test_encrypted_report_round_trip_and_wrong_key(self):
        sample = trial.assess("hello", recording(), [])
        report = dict(kind="speech-test-only", cases=dict.fromkeys(trial.CASES, sample))
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, STATE_ENCRYPTION_KEY="test"), \
                patch.object(trial, "store", return_value=trial.PREFIX + b"a"*64) as put:
            digest = trial.archive(report)
            encrypted, name = put.call_args.args
            self.assertNotIn(b"speech-test-only", encrypted)
            self.assertEqual(name, trial.NAME)
            target = Path(root) / "review"
            with patch("daily_state.resolve", return_value=encrypted):
                with patch.dict(os.environ, STATE_ENCRYPTION_KEY=""), self.assertRaises(ValueError):
                    trial.restore(digest, target)
                with patch.dict(os.environ, STATE_ENCRYPTION_KEY="different"), self.assertRaises(InvalidToken):
                    trial.restore(digest, target)
                trial.restore(digest, target)
            self.assertEqual((target / "story.wav").read_bytes(), base64.b64decode(recording()))
            self.assertNotIn("wav", json.loads((target / name).read_text())["cases"]["story"])
