import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from pydub import AudioSegment

import checkpoint_storage
import preview_archive
from ada_trial import TamilVoice, prefer_retry, summarize, verify_take
from creative_rehearsal import IncompleteGeneration, direct, write_cases
from editorial_review import claim_issues
from qualification_jobs import jobs
from reference_trial import aggregate, calibrate, measurements, readings
from speech_benchmark import LINES, audition, compare, verified
from speech_verification import tokens
from tiny_voice import TinyVoice


class PreviewRecovery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.objects = {}
        self.client = Mock()
        self.client.list_objects_v2.return_value = {"IsTruncated": False}
        self.client.put_object.side_effect = lambda **kw: self.objects.update({kw["Key"]: kw["Body"]})
        self.client.get_object.side_effect = lambda **kw: {"Body": io.BytesIO(self.objects[kw["Key"]])}
        for target in ("preview_archive._client", "checkpoint_storage._client"):
            self.enterContext(patch(target, return_value=self.client))
        self.enterContext(patch.dict(os.environ, STATE_ENCRYPTION_KEY="unit-test", CHECKPOINT_STORAGE="mock",
                                     GITHUB_SHA="test"))
        for name in preview_archive.FILES:
            (self.root / name).write_bytes(b"private test content")
        (self.root / preview_archive.FILES[3]).write_text(json.dumps(
            dict(release_eligible=False, sha256=hashlib.sha256(b"private test content").hexdigest())))

    def test_restore_is_authenticated_and_atomic(self):
        digest = preview_archive.archive(self.root)
        self.assertFalse(any(b"private test content" in b for b in self.objects.values()))
        restored = self.root / "recovered"
        preview_archive.restore(digest, restored)
        for name in preview_archive.FILES:
            self.assertEqual((restored / name).read_bytes(), (self.root / name).read_bytes())
        self.objects[next(iter(self.objects))] = b"bad"
        with self.assertRaises(checkpoint_storage.CheckpointError):
            preview_archive.restore(digest, self.root / "broken")
        self.assertFalse((self.root / "broken").exists())

    def test_storage_limit_prevents_first_write(self):
        self.client.list_objects_v2.return_value = dict(IsTruncated=False, Contents=[
            dict(Key="v1/private-preview.json/example", Size=70*preview_archive.MIB)])
        with self.assertRaises(ValueError):
            preview_archive.archive(self.root)
        self.client.put_object.assert_not_called()

    def test_only_bad_line_is_retried_and_selected_audio_is_kept(self):
        voice = TamilVoice.__new__(TamilVoice)
        voice.count, voice.results, voice.holds, voice.output = 0, [], [], self.root
        (self.root / "takes.zip").write_bytes(b"")
        voice.synthesize = Mock(return_value=AudioSegment.silent(duration=500))
        with patch("ada_trial.verify_take", side_effect=[{"issues": []}, {"issues": ["CTC"]}, {"issues": []}]):
            voice("one")
            voice("two")
        self.assertEqual([c.args for c in voice.synthesize.call_args_list], [("one", 1.0), ("two", 1.0), ("two", 1.08)])
        self.assertEqual(voice.holds, [])
        with zipfile.ZipFile(self.root / "takes.zip") as archive:
            self.assertEqual(archive.namelist(), ["01.wav", "02.wav"])

    def test_regressed_retry_is_not_rendered_or_archived(self):
        voice = TamilVoice.__new__(TamilVoice)
        voice.count, voice.results, voice.holds, voice.output = 0, [], [], self.root / "takes"
        voice.output.mkdir()
        voice.synthesize = Mock(side_effect=[AudioSegment.silent(duration=n, frame_rate=24000) for n in (500, 700)])
        first = dict(issues=["transcript"], metrics=measurements(["மணி"], ["மழை"], ["மணி"]))
        worse = dict(issues=["transcript"], metrics=measurements(["மணி"], ["மழை", "மழை"], ["மணி"]))
        with patch("ada_trial.verify_take", side_effect=[first, worse]):
            self.assertEqual(len(voice("மணி")), 730)
        self.assertEqual(voice.holds, [1])
        report = summarize(voice.results)
        self.assertEqual(report["final"], report["initial"])
        self.assertNotEqual(report["final"], report["last_attempt"])
        with zipfile.ZipFile(voice.output / "takes.zip") as archive:
            self.assertEqual(len(AudioSegment.from_wav(io.BytesIO(archive.read("01.wav")))), 500)

    def test_critical_changes_veto_better_edit_scores(self):
        expected = ["மீனா", "வரவில்லை"]
        def candidate(words):
            return dict(issues=["Tamil ASR"], metrics=measurements(expected, expected, words))
        first = candidate(["மணி", "மணி", "வரவில்லை"])
        self.assertFalse(prefer_retry(first, candidate(["மீனா", "வந்தாள்"])))
        self.assertFalse(prefer_retry(first, candidate(["7", "வரவில்லை"])))
        self.assertTrue(prefer_retry(first, candidate(["மீன", "வரவில்லை"])))

    def test_acoustic_gap_is_held_even_with_exact_text(self):
        tone = AudioSegment(b"\x00\x20" * 4800, sample_width=2, frame_rate=24000, channels=1)
        take = tone + AudioSegment.silent(duration=1100, frame_rate=24000) + tone
        with patch("ada_trial.readings", return_value=([dict(start=0, end=1.5, text="மணி")], "மணி")):
            checks = verify_take("மணி", take)
        self.assertIn("long internal silence", checks["issues"])
        self.assertEqual(checks["acoustics"]["longest_internal_pause_ms"], 1100)


class Qualification(unittest.TestCase):
    def test_pickups_cannot_erase_the_original_qualification_result(self):
        synth = Mock(return_value=AudioSegment.silent(duration=600, frame_rate=24000))
        retry = Mock()
        with patch("speech_benchmark.sound_scores", return_value={}), \
                patch("speech_benchmark.compare", return_value=dict(held_lines=[2, 4], release_eligible=False)), \
                patch("speech_benchmark.verify_take", side_effect=[
                    dict(issues=[], metrics={"whisper": {"wer": [0, 5]}, "ctc": {"wer": [0, 5]}}),
                    dict(issues=[], metrics={"whisper": {"wer": [1, 5]}, "ctc": {"wer": [0, 5]}})]), \
                patch("builtins.print"):
            result = audition("ada", synth, Mock(), retry)
        self.assertEqual([c.args[0] for c in retry.call_args_list], [LINES[1], LINES[3]])
        self.assertEqual(result["held_lines"], [2, 4])
        self.assertEqual(result["accepted_pickups"], [2])
        self.assertEqual(result["remaining_holds"], [4])
        self.assertFalse(result["release_eligible"])

    def test_tiny_voice_comparison_uses_same_text_without_repeating_schedule_trial(self):
        synth = Mock(return_value=AudioSegment.silent(duration=600, frame_rate=24000))
        with patch("speech_benchmark.sound_scores", return_value={}), \
                patch("speech_benchmark.readings", return_value=([], "")) as read, \
                patch("builtins.print") as notices:
            report = audition("female", synth, Mock())
        self.assertEqual(tuple(c.args[0] for c in synth.call_args_list), LINES)
        self.assertEqual(read.call_count, len(LINES))
        self.assertEqual(report["metrics"]["count"], len(LINES))
        self.assertFalse(report["release_eligible"])
        self.assertNotIn(LINES[0], str(notices.call_args_list))

    def test_tiny_voice_rejects_unknown_text_before_inference(self):
        voice = TinyVoice.__new__(TinyVoice)
        voice.vocab = {"c:அ": 1}
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            voice.synthesize("அ1", "male")

    def test_component_changes_do_not_render_an_unrelated_reel(self):
        self.assertEqual(jobs({"ada_trial.py"}), ["speech"])
        self.assertEqual(jobs({"film_art.py"}), ["visual"])
        self.assertEqual(jobs({"editorial_review.py"}), ["writing"])
        self.assertEqual(jobs({"creative_rehearsal.py", "reference_trial.py"}), ["writing", "speech"])
        self.assertEqual(jobs({"reference_trial.py", "motion_preview.py"}), ["motion"])
        self.assertEqual(jobs(None), ["writing", "motion"])
        self.assertEqual(jobs(None, "speech"), ["speech"])

    def test_timing_trial_alternates_order_and_rejects_timestamp_drift(self):
        clip = ([dict(text="மணி", start=0, end=1)], "மணி")
        with patch("speech_benchmark.parallel_available", return_value=True), \
                patch("speech_benchmark.readings", return_value=clip) as read:
            report = compare([("மணி", "A"), ("மணி", "B")])
            self.assertFalse(report["release_eligible"])
            self.assertEqual([(c.args[0], c.kwargs["parallel"]) for c in read.call_args_list[2:]],
                             [("A", False), ("A", True), ("B", True), ("B", False)])
            read.side_effect = [clip, clip, clip, ([dict(text="மணி", start=0, end=1.1)], "மணி")]
            with self.assertRaisesRegex(ValueError, "timestamps"):
                compare([("மணி", "A")])
        with self.assertRaisesRegex(ValueError, "DNSMOS"):
            verified(b"truncated")

    def test_separate_reader_matches_do_not_qualify_a_voice(self):
        clips = [("வரவில்லை", "a"), ("மணி", "b")]
        with patch("speech_benchmark.readings", side_effect=[
                ([dict(text="வரவில்லை")], "வந்தார்"), ([dict(text="மழை")], "மணி")]):
            report = compare(clips, benchmark=False)
        self.assertEqual(report["metrics"]["both_exact"], 0)
        self.assertEqual(report["mismatch_lines"], {"whisper": [2], "ctc": [1]})
        self.assertEqual(report["held_lines"], [1, 2])
        self.assertEqual(report["critical_lines"], [1])
        self.assertFalse(report["release_eligible"])

    def test_readers_share_one_waveform_and_preserve_independent_results(self):
        for cores in (2, 4):
            with self.subTest(cores=cores), patch.dict(os.environ, STUDIO_MODELS="models",
                    TAMIL_ASR_DIR="ctc", OMP_NUM_THREADS="2"), \
                    patch("os.sched_getaffinity", return_value=set(range(cores)), create=True), \
                    patch("studio_media.decode_speech", return_value=Mock(size=16000)) as decode, \
                    patch("studio_media.whisper_cues", return_value=[{"text": "மணி"}]) as whisper, \
                    patch("tamil_asr_probe.transcribe_samples", return_value="மழை") as tamil:
                self.assertEqual(readings("clip"), ([{"text": "மணி"}], "மழை"))
                decode.assert_called_once()
                self.assertIs(whisper.call_args.args[1], tamil.call_args.args[1])
                self.assertEqual(whisper.call_args.kwargs["cpu_threads"], 2)

    def test_boundary_error_is_not_an_exact_match(self):
        ref = tokens("மணி சத்தம்")
        row = measurements(ref, tokens("மணிசத்தம்"), ref)
        scored = aggregate([row])
        self.assertEqual(scored["whisper"]["boundaries_only"], 1)
        self.assertEqual(scored["whisper"]["exact"], 0)
        self.assertEqual(scored["whisper"]["ger"], 0)
        self.assertEqual(scored["ctc"]["exact"], 1)

    def test_graphemes_and_corpus_weighting(self):
        one = measurements(["கி"], ["கு"], [])
        self.assertEqual(one["whisper"]["cer"], [1, 2])
        self.assertEqual(one["whisper"]["ger"], [1, 1])
        ref = tokens("12 மணி இல்லை")
        two = measurements(ref, ref, tokens("7 மணி"))
        self.assertTrue(two["ctc"]["numbers"])
        self.assertTrue(two["ctc"]["possible_negation"])
        self.assertEqual(aggregate([one, two])["whisper"]["wer"], .25)

    def test_director_discards_truncation_and_stops_after_one_retry(self):
        writer = Mock()
        writer.generate.side_effect = [IncompleteGeneration("length"), "open\nturn\npayoff"]
        with patch("builtins.print"):
            self.assertEqual(direct(writer, "original"), "open\nturn\npayoff")
        self.assertEqual([c.kwargs["limit"] for c in writer.generate.call_args_list], [512, 768])
        writer.generate.reset_mock()
        writer.generate.side_effect = IncompleteGeneration("length")
        with patch("builtins.print"), self.assertRaises(IncompleteGeneration):
            direct(writer, "original")
        self.assertEqual(writer.generate.call_count, 2)

    def test_month_swap_is_not_a_valid_match(self):
        notes = ["The library received 80 books in May and 50 in June."]
        raw = json.dumps(dict(checks=[dict(scene=0, status="supported", sources=[0], issues=[])]))
        for number, held in ((80, True), (50, False)):
            scene = dict(narration=f"ஜூன் மாதம் {number} புத்தகங்கள் வந்தன.", evidence_ids=[0])
            self.assertEqual(bool(claim_issues(raw, [scene], notes)), held)

    def test_human_calibration_does_not_hide_disagreement(self):
        with patch("reference_trial.samples", return_value=[("மணி", "sample")]), \
                patch("reference_trial.readings", return_value=([dict(text="மணி")], "மழை")), \
                patch("builtins.print") as notices:
            report = calibrate(None)
        self.assertEqual((report["whisper"], report["ctc"], report["both"], report["disagreement"]), (1, 0, 0, 1))
        self.assertNotIn("மணி", str(notices.call_args_list))
        self.assertFalse(report["release_eligible"])

    def test_planning_and_voiceover_are_separate(self):
        writer = Mock(model="challenger")
        writer.generate.side_effect = ["plan the contrast\nshow the wells\nleave cause open", "1990ல் இந்த ஊரில் 12 கிணறுகள் இருந்தன.\n"
                                       "2020ல் 7 கிணறுகள் மட்டுமே இருந்தன.\nஏன் என்று தெரியவில்லை."]
        with patch.dict("creative_rehearsal.SCREEN", {"wells": "brief"}, clear=True), patch("builtins.print"):
            result = write_cases(writer)
        self.assertIn("plan the contrast", writer.generate.call_args.args[0])
        self.assertNotIn("plan the contrast", result["wells"])
        self.assertEqual(writer.generate.call_count, 2)
