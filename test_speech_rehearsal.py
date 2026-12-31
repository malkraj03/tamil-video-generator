import base64
import io
import json
import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
from cryptography.fernet import InvalidToken

import speech_rehearsal as trial


def recording(peak=4000):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(np.full(16000, peak, dtype="<i2").tobytes())
    return base64.b64encode(stream.getvalue()).decode()


class SpeechRehearsalTests(unittest.TestCase):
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
                patch.object(trial, "worker", side_effect=[recording(), "[]"] * len(trial.CASES)) as worker:
            report = trial.rehearse()
        self.assertTrue(all(not row["matched"] for row in report["cases"].values()))
        for call in worker.call_args_list[1::2]:
            self.assertEqual(set(call.kwargs), {"role", "model", "audio"})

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
