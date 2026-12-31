"""Offline incident regressions. No production state, model requests or publication."""
import base64
import json
import os
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pydub import AudioSegment
from pydub.generators import Sine

import fact_short
from caption_engine import ASRDisagreement, InvalidTranscript, TranscriptMismatch, _aligned_cues, transcribe_voice
from gemini_engine import GeminiEngine
from natural_speech import delivery_style
from production_budget import BudgetHold
from reference_research import (Abstained, InsufficientResearch, InvalidSelection, fetch_pages,
                                rank_pages, select_notes)
from speech_verification import comparison
from tts_engine import SentenceAudio, TTSEngine


def page(i):
    return dict(title=f"Steam engine {i}", url=f"https://en.wikipedia.org/?curid={i}",
                sentences=[f"Steam engine {i} powered the machinery in workshop {j}." for j in range(4)])


def selection(n):
    return json.dumps([[i % 2, i // 2] for i in range(n)])


class ResearchRecovery(unittest.TestCase):
    def setUp(self):
        self.engine = GeminiEngine.__new__(GeminiEngine)
        self.engine.client, self.engine.model_name, self.engine.fallback_models = Mock(), "fixture", []
        self.pages = [page(1), page(2)]

    def test_cardinality_and_provenance(self):
        for n in (4, 8):
            notes = select_notes(selection(n), self.pages)["evidence"]
            self.assertEqual(len(notes), n)
            for i, note in enumerate(notes):
                original = self.pages[i % 2]
                self.assertEqual(note, dict(note=original["sentences"][i // 2],
                                            sources=[original["url"]], title=original["title"]))
        with self.assertRaises(InsufficientResearch):
            select_notes(selection(3), self.pages)
        with self.assertRaises(InvalidSelection):
            select_notes(selection(9), self.pages)

    def test_bad_coordinates_repetition_and_fabrication(self):
        for raw in ("not json", '{"note":"invented"}', '[[0,0],[0,1],[1,0],[99,2]]',
                    '[[0,0],[0,1],[1,0],[1,0]]', '[[0,0],[0,1],[1,0],[true,1]]'):
            with self.subTest(raw=raw), self.assertRaises(InvalidSelection):
                select_notes(raw, self.pages)
        self.pages[1]["sentences"][0] = self.pages[0]["sentences"][0].upper()
        with self.assertRaises(InvalidSelection):
            select_notes(selection(4), self.pages)

    def test_duplicate_and_single_source(self):
        for field in ("title", "url"):
            with self.assertRaises(InsufficientResearch):
                select_notes(selection(4), [page(1), dict(page(2), **{field: page(1)[field]})])
        with self.assertRaises(InsufficientResearch):
            select_notes("[[0,0],[0,1],[0,2],[0,3]]", self.pages)
        clone = dict(page(3), sentences=page(1)["sentences"])
        self.assertEqual(len(rank_pages([page(1), clone, page(1)], "Steam")), 1)

    def test_multiple_queries_and_non_intro_passages(self):
        calls = []
        def lookup(**params):
            if "gsrsearch" in params:
                calls.append(params["gsrsearch"])
                return [dict(ns=0, pageid=len(calls), title=f"Steam {len(calls)}", extract="Short.")]
            return [dict(extract="== History ==\n" + page(params["pageids"])["sentences"][0])]
        with patch("reference_research._wiki", side_effect=lookup):
            pages = fetch_pages("How does a steam engine work?")
            fetch_pages("How does a steam engine work?", expanded=True)
        self.assertEqual(len(set(calls)), 4)
        self.assertEqual(calls[0], "How does a steam engine work?")
        self.assertEqual(pages[0]["sentences"], [page(1)["sentences"][0]])

    def test_three_selected_expand_once(self):
        with patch("gemini_engine.fetch_pages", side_effect=[self.pages, [page(3)]]) as fetch, \
                patch("gemini_engine._generate_with_retry", side_effect=[selection(3), selection(4)]) as ask:
            packet = self.engine._evergreen("Steam engine")
        self.assertEqual(ask.call_count, 2)
        self.assertTrue(fetch.call_args.kwargs["expanded"])
        self.assertIn(page(3)["url"], packet["sources"])

    def test_no_question_retries_only_with_new_evidence(self):
        self.engine.used_topics = []
        self.engine._save_used_topics = Mock()
        question = "What did steam engines power?"
        for extra in (self.pages, [page(3)]):
            with patch("gemini_engine.fetch_pages", side_effect=[self.pages, extra]) as fetch, \
                    patch("gemini_engine._generate_with_retry", side_effect=[
                        "Steam engine", "NONE", question, selection(4)]) as ask:
                if extra == self.pages:
                    with self.assertRaises(InsufficientResearch):
                        self.engine.reference_first_short("Science")
                    self.assertEqual(ask.call_count, 2)
                    self.engine._save_used_topics.assert_not_called()
                else:
                    result = self.engine.reference_first_short("Science")
                    self.assertIn(page(3)["sentences"][0], ask.call_args_list[2].args[2])
                    self.assertEqual(ask.call_args.kwargs["route_kind"], "reference_selection")
                    self.assertEqual((result["topic"], len(result["evidence"])), (question, 4))
                self.assertTrue(fetch.call_args.kwargs["expanded"])

    def test_selection_charged_twice_then_rejected(self):
        with tempfile.TemporaryDirectory() as directory, patch("model_routing.STATE_DIR", Path(directory)), \
                patch.dict(os.environ, AUTOMATION_STATE_GIT=""), patch("free_tier.enabled", return_value=True), \
                patch("free_tier.reserve") as reserve, patch("gemini_engine.record") as report, \
                patch("gemini_engine.fetch_pages", side_effect=[self.pages, [page(3)]]):
            self.engine.client.models.generate_content.return_value.text = selection(3)
            with self.assertRaises(InsufficientResearch):
                self.engine._evergreen("Steam engine")
            self.assertEqual(reserve.call_count, 2)
            self.assertEqual(report.call_args.kwargs["selected_passages"], 3)
            self.assertEqual(report.call_args.args[0], "INSUFFICIENT_RESEARCH")

    def test_empty_or_only_three_retrieved_never_call_selector(self):
        for pages in ([], [dict(page(1), sentences=page(1)["sentences"][:2]),
                           dict(page(2), sentences=page(2)["sentences"][:1])]):
            with patch("gemini_engine.fetch_pages", return_value=pages) as fetch, \
                    patch("gemini_engine._generate_with_retry") as ask, self.assertRaises(InsufficientResearch):
                self.engine._evergreen("Steam")
            self.assertEqual(fetch.call_count, 2)
            ask.assert_not_called()

    def test_explicit_abstention_and_unverified_claims(self):
        with patch("gemini_engine.fetch_pages", return_value=self.pages), \
                patch("gemini_engine._generate_with_retry", return_value="[]") as ask:
            for subject in ("Steam engine", "Latest results today", "Disputed discovery"):
                with self.assertRaises(Abstained):
                    self.engine._evergreen(subject)
            self.assertEqual(ask.call_count, 1)

    def test_second_topic_after_exhaustion_but_not_quota_hold(self):
        engine = Mock()
        engine.research_topic.side_effect = InsufficientResearch("three passages")
        engine.reference_first_short.return_value = {"topic": "Moon phases"}
        with patch("fact_short.GeminiEngine", return_value=engine), patch("fact_short.Manager") as manager, \
                patch("fact_short.free_tier.enabled", return_value=True), \
                patch("fact_short._produce_topic", return_value="approved") as render:
            self.assertEqual(fact_short.produce(), "approved")
            manager.return_value.guard.assert_called_once_with("automatic_fallback")
            self.assertNotEqual(engine.generate_topic.call_args.kwargs["category"],
                                engine.reference_first_short.call_args.args[0])
            self.assertEqual(render.call_args.args[1]["topic"], "Moon phases")
            engine.research_topic.side_effect = BudgetHold("exhausted")
            with self.assertRaises(BudgetHold):
                fact_short.produce()
            engine.reference_first_short.assert_called_once()


def cue(text, end=.8):
    return json.dumps([dict(start=0, end=end, text=text, en="Test")])


class SpeechRecovery(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, TAMIL_ASR_MODEL_DIR=""))
        self.sa = SentenceAudio("மீரா வரவில்லை", self.root / "story.wav", 1, 3, "Story")

    def test_normalized_verbatim(self):
        for script, heard in [("மீரா சொன்னாள்", "மீரா சொன்னாள்"),
                              ("மீரா சொன்னாள்", unicodedata.normalize("NFD", "மீரா,   சொன்னாள்!")),
                              ("AI battery controller இங்கே", "A I Battery Controller இங்கே."),
                              ("24 மணி நேரம்", "இருபத்து நான்கு மணி நேரம்"),
                              ("12 நாட்கள்", "பன்னிரண்டு நாட்கள்"), ("௫ நாட்கள்", "5 நாட்கள்"),
                              ("Thanjavur கோவில்", "தஞ்சாவூர் கோவில்")]:
            with self.subTest(script=script):
                self.sa.sentence = script
                self.assertEqual(_aligned_cues(cue(heard), self.sa)[0]["text"], heard)

    def test_story_spoken_variants_keep_actual_cues(self):
        for script, heard in [
                ("fuse balcony interval", "ஃபியூஸ் பால்கனி இன்டர்வல்"),
                ("fuse ஐக் கண்டேன்", "ஃபியூஸைக் கண்டேன்"),
                ("அடிச்சுது சொல்லாம தடவை", "அடிச்சது சொல்லாமல் தடவ"),
                ("பேர்தானே", "பேரு தானே"),
                ("பேர் தானே", "பேருதானே"),
                ("interval நேரம்", "இன்டர்வெல் நேரம்"),
                ("மணி சத்தம் கேட்டது", "மணி சத்தம் கேட்டுது"),
                ("மணி சத்தம் கேட்டது", "மணிசத்தம் கேட்டது"),
                ("பால்கனியில்", "பால்கனியில"),
                ("யாராவது உள்ளே இருக்கிறார்களா", "யாராவது உள்ள இருக்கிறார்களா"),
                ("கடிகாரத்தைப் பார்", "கடிகாரத்தை பார்"),
                ("மேலே பார்க்கவில்லை", "மேல பார்க்கவில்லை"),
                ("பருத்திக் கயிறு", "பருத்தி கயிறு"),
                ("கம்பிக்குக் கீழே சென்றது", "கம்பிக்கு கீழ சென்றது"),
                ("முதல் முறையாக", "முதல் முறையா"),
                ("நாற்காலி மட்டும் தனியாக இருந்தது", "நாற்காலி மட்டும் தனியா இருந்தது"),
                ("கண்களைப் பார்த்தார்", "கண்களை பார்த்தார்"),
                ("தேநீரில் கயிறை", "தேனீரில் கயிற்றை"),
                ("மேலே பார்க்கவில்லை", "மேல பார்க்கவில்ல"),
                ("மின்சாரம் இல்லாமல்", "மின்சாரம் இல்லாம"),
                ("ரவி மாமா", "ரவிமாமா"),
                ("திரும்பிப் பார்க்கவே இல்லை", "திரும்பி பார்க்கவே இல்லை"),
                ("மட்டும் தானே", "மட்டும்தானே"),
                ("பதில் இல்லை", "பதில் இல்ல"),
                ("அம்மாவின் இடம்", "அம்மாவுடைய இடம்"),
                ("வேறு யாராவது", "வேற யாராவது"),
                ("மீனா கழற்றிய", "மீனா கழட்டிய"),
                ("மணியைப் பார்த்தேன்", "மணியை பார்த்தேன்"),
                ("நாற்காலியைத் தள்ளினாள்", "நாற்காலியை தள்ளினாள்"),
                ("கடிகாரத்தைக் கண்டேன்", "கடிகாரத்தை கண்டேன்")]:
            with self.subTest(script=script):
                self.sa.sentence = script
                self.assertEqual(_aligned_cues(cue(heard), self.sa)[0]["text"], heard)
                with patch.object(self.sa, "section", "Hook"), self.assertRaises(TranscriptMismatch):
                    _aligned_cues(cue(heard), self.sa)

    def test_story_variants_do_not_hide_missing_or_changed_speech(self):
        for script, heard in [
                ("காலி balcony", "காளி பால்கனி"),
                ("காட்டு ன்னார்", "காட்டினார்"),
                ("அடிச்சது", "இடிச்சது"),
                ("பக்கம்", "பக்கமும்"),
                ("வைத்தாள்", "வைத்தான்"),
                ("மீண்டும்", "மீண்டு"),
                ("இங்கே நாம", "நீங்க நாவ"),
                ("உன் கடிகாரம்", "உங்க கடிகாரம்"),
                ("உன் கடிகாரத்தைப் பார்", "உங்கள் கடிகாரத்தைப் பார்"),
                ("மட்டும் தனியாக இருந்தது", "மட்டும் இருந்தது"),
                ("மட்டும் தனியாக இருந்தது", "மட்டும் தனியா இருந்தது இல்லை"),
                ("தனியாக வந்தாள்", "தனியா வந்தாள்"),
                ("திரும்பிப் வந்தாள்", "திரும்பி வந்தாள்"),
                ("பதில் இல்லை", "பதில்"),
                ("மின்சாரம் இல்லை", "மின்சாரம் இருக்கு"),
                ("கழற்றிய", "கழிப்பறை"),
                ("ஃபியூஸ் இப்போது", "பூசிப்போத்து"),
                ("திருப்பினார்", "தட்டினார்"),
                ("என்று பார்", "என்றபார்"),
                ("உள்ளே", "உள்ள"),
                ("மணி சத்தம்", "சத்தம்"),
                ("கயிறு", "கையில"),
                ("இழுத்தார்கள்", "இடித்தார்கள்"),
                ("முடிச்சை அவிழ்க்காதே", "முடிச்ச அவள் காது"),
                ("முடிச்சை அவிழ்க்காதே", "முடிச்சை அவிழ்"),
                ("விரல்களில்", "விரல் வலியில்"),
                ("ஒலிக்கிறது", "ஒளிகிறது"),
                ("மின்சாரம்", "மின்னாரம்"),
                ("கயிறை", "கயிறு"),
                ("பார்க்கவில்லை", "பார்க்க"),
                ("கண்களைப் மூடினார்", "கண்களை மூடினார்"),
                ("fuse ஐக் கண்டேன்", "ஃபியூஸ் கண்டேன்"),
                ("balcony interval", "பால்கனி"),
                ("மணியைப் அடித்தாள்", "மணியை அடித்தாள்"),
                ("பேர்தானே", "பேரு"),
                ("fuse இல்லை", "ஃபியூஸ் இருக்கு")]:
            with self.subTest(script=script), self.assertRaises(TranscriptMismatch):
                self.sa.sentence = script
                _aligned_cues(cue(heard), self.sa)

    def test_no_fuzzy_exceptions(self):
        self.sa.sentence = "மீரா இன்று 24 battery cells வாங்கவில்லை"
        for text in ("மீரா 24 battery cells வாங்கவில்லை", "மீரா இன்று 24 புதிய battery cells வாங்கவில்லை",
                     "மீரா இன்று இன்று 24 battery cells வாங்கவில்லை", "மீரா இன்று 24 battery cells வாங்கினாள்",
                     "மீரா இன்று 25 battery cells வாங்கவில்லை", "மீரா இன்று 2.4 battery cells வாங்கவில்லை",
                     "மீரா இன்று -24 battery cells வாங்கவில்லை", "ரீரா இன்று 24 battery cells வாங்கவில்லை",
                     "Meera இன்று 24 battery cells வாங்கவில்லை", "மீரா இன்று 24 battery cell வாங்கவில்லை"):
            with self.subTest(text=text), self.assertRaises(TranscriptMismatch):
                _aligned_cues(cue(text), self.sa)

    def test_disagreement_never_repairs_or_approves(self):
        repair = Mock()
        with patch.dict(os.environ, TAMIL_ASR_MODEL_DIR="fixture"), \
                patch("caption_engine.independent_transcript", return_value="மீரா வந்தாள்"), \
                patch("caption_engine._transcribe_one", side_effect=lambda sa, *_: setattr(
                    sa, "spoken_cues", json.loads(cue(sa.sentence)))), self.assertRaises(ASRDisagreement):
            transcribe_voice([self.sa], engine=Mock(), repair=repair)
        repair.assert_not_called()

    def test_one_pickup_removes_both_bad_cache_entries(self):
        good = self.root / "good.wav"
        good.touch()
        first, second = self.root / "bad.wav", self.root / "retake.wav"
        first.touch()
        self.sa.speech_cache_path = first
        def pickup(sa):
            self.assertFalse(first.exists())
            sa.speech_cache_path = second
            second.touch()
        repair = Mock(side_effect=pickup)
        with patch("caption_engine._transcribe_one", side_effect=TranscriptMismatch("wrong", "மீரா வந்தாள்")) as check, \
                self.assertRaises(TranscriptMismatch):
            transcribe_voice([self.sa], engine=Mock(), repair=repair)
        self.assertEqual(check.call_count, 2)
        repair.assert_called_once_with(self.sa)
        self.assertFalse(second.exists())
        self.assertTrue(good.exists())

    def test_truncated_riff_cache_does_not_block_fresh_speech(self):
        with patch("natural_speech.GEMINI_API_KEY", "fixture"), patch("natural_speech.genai.Client") as client, \
                patch("free_tier.enabled", return_value=True), patch("free_tier.reserve") as debit, \
                patch("model_routing.STATE_DIR", self.root), patch.dict(os.environ, AUTOMATION_STATE_GIT=""):
            engine = TTSEngine(output_dir=self.root, purpose="story", expressive_voice="Sulafat", provider="gemini")
            speaker = engine._narrator
            text = self.sa.sentence
            cached = speaker._cache_path(speaker.model, delivery_style("Story", "story", text), text)
            cached.write_bytes(b"RIFF1234WAVE")
            with Sine(440).to_audio_segment(duration=1000).export(format="wav") as wav:
                valid = wav.read()
            client.return_value.interactions.create.return_value.output_audio.data = base64.b64encode(valid)
            speaker.synthesize(text, self.sa.audio_path, "Story")
            debit.assert_called_once()
            self.assertEqual(cached.read_bytes(), valid)
            self.assertEqual(self.sa.audio_path.read_bytes(), valid)

    def test_fresh_staged_story_does_not_restore_an_unverified_retake(self):
        with patch("natural_speech.GEMINI_API_KEY", "fixture"), patch("natural_speech.genai.Client") as client, \
                patch("campaign.active", return_value=True), patch("model_routing.STATE_DIR", self.root), \
                patch("free_tier.enabled", return_value=True), patch("free_tier.reserve"), \
                patch.dict(os.environ, AUTOMATION_STATE_GIT=""):
            engine = TTSEngine(output_dir=self.root, purpose="story", expressive_voice="Sulafat", provider="gemini")
            actor = engine._narrator
            style = delivery_style("Story", "story", self.sa.sentence, pickup=True)
            self.assertNotIn("Colloquial Indian Tamil", style)
            cached = actor._cache_path(actor.model, style, self.sa.sentence)
            with Sine(220).to_audio_segment(duration=1000).export(cached, format="wav"):
                pass
            with Sine(440).to_audio_segment(duration=1000).export(format="wav") as wav:
                replacement = wav.read()
            request = client.return_value.interactions.create
            request.return_value.output_audio.data = base64.b64encode(replacement)
            actor.synthesize(self.sa.sentence, self.sa.audio_path, "Story", pickup=True)
            request.assert_called_once()
            self.assertEqual(self.sa.audio_path.read_bytes(), replacement)

    def test_real_reel_callback_replaces_cached_stem_and_rechecks_cues(self):
        with patch("natural_speech.GEMINI_API_KEY", "fixture"), patch("natural_speech.genai.Client") as client, \
                patch("model_routing.STATE_DIR", self.root), patch.dict(os.environ, AUTOMATION_STATE_GIT=""), \
                patch("free_tier.enabled", return_value=True), patch("free_tier.reserve") as reserve, \
                patch("caption_engine._generate_with_retry", side_effect=[cue("மீரா வந்தாள்"), cue(self.sa.sentence)]):
            engine = TTSEngine(output_dir=self.root, purpose="story", expressive_voice="Sulafat", provider="gemini")
            speaker = engine._narrator
            cached = speaker._cache_path(speaker.model, delivery_style("Story", "story", self.sa.sentence), self.sa.sentence)
            with Sine(220).to_audio_segment(duration=1000).export(cached, format="wav"):
                pass
            with Sine(440).to_audio_segment(duration=1500).export(format="wav") as wav:
                replacement = wav.read()
            request = client.return_value.interactions.create
            request.return_value.output_audio.data = base64.b64encode(replacement)
            tracks = engine.generate_scene_audio([{"sentences": [self.sa.sentence]}], "story")
            request.assert_not_called()
            transcribe_voice(tracks, engine=Mock(), repair=engine.repair_chapter)
            reserve.assert_called_once()
            request.assert_called_once()
            content = request.call_args.kwargs["input"][0]["content"][0]
            self.assertEqual(content["text"], self.sa.sentence)
            self.assertIn("Retake:", content["annotations"][0]["style"])
            self.assertFalse(cached.exists())
            self.assertEqual(tracks[0].speech_cache_path.read_bytes(), replacement)
            self.assertAlmostEqual(tracks[0].duration_s, 1.5)
            self.assertEqual(tracks[0].spoken_cues[0]["text"], self.sa.sentence)

    def test_resumed_rejected_take_uses_pickup_style(self):
        with patch("natural_speech.GEMINI_API_KEY", "fixture"), patch("natural_speech.genai.Client"), \
                patch("campaign.active", return_value=True), patch("campaign.rejected_take", return_value=True), \
                patch("campaign.restore_splice_source", return_value=()), \
                patch("campaign.stage", side_effect=lambda name, inputs, run, *args, **kwargs: run()), \
                patch("natural_speech.GeminiNarrator.synthesize", return_value=self.root / "pickup.wav") as speak, \
                patch.object(TTSEngine, "_duration", return_value=1):
            engine = TTSEngine(output_dir=self.root, purpose="story", expressive_voice="Sulafat", provider="gemini")
            track, = engine.generate_scene_audio([{"sentences": [self.sa.sentence]}], "story")
            self.assertTrue(track.pickup)
            speak.assert_called_once_with(self.sa.sentence, track.audio_path, "Story", pickup=True)

    def test_only_failed_segment_retimed(self):
        first = SentenceAudio("மீரா", self.root / "first.wav", 1, 0, "Story")
        def pickup(sa):
            sa.duration_s = 2
        def recognize(sa, *_):
            if sa is self.sa and sa.duration_s == 1:
                raise TranscriptMismatch("wrong", "மீரா")
            sa.spoken_cues = [dict(text=sa.sentence, start=0, end=sa.duration_s)]
        with patch("caption_engine._transcribe_one", side_effect=recognize) as check:
            transcribe_voice([first, self.sa], engine=Mock(), repair=pickup)
        self.assertEqual([call.args[0].scene_idx for call in check.call_args_list], [0, 3, 3])
        self.assertEqual(self.sa.spoken_cues[0]["end"], 2)

    def test_long_monologue_uses_two_scene_groups(self):
        scenes = [{"sentences": ["மீரா " * 35]} for _ in range(4)]
        with patch("natural_speech.GEMINI_API_KEY", "fixture"), patch("natural_speech.genai.Client"), \
                patch("natural_speech.GeminiNarrator.synthesize"), patch.object(TTSEngine, "_duration", return_value=20):
            engine = TTSEngine(output_dir=self.root, purpose="story", expressive_voice="Sulafat", provider="gemini")
            tracks = engine.generate_scene_audio(scenes, "story")
        self.assertEqual([t.scene_idx for t in tracks], [0, 2])
        self.assertEqual(sum(len(t.sentence.split()) for t in tracks), 140)

    def test_short_silence_and_chunked_transcription(self):
        with AudioSegment.silent(duration=1000).export(self.sa.audio_path, format="wav"), \
                self.assertRaises(TranscriptMismatch):
            transcribe_voice([self.sa], engine=Mock())
        tone = Sine(400).to_audio_segment(duration=15500)
        self.sa.duration_s = 32
        with (tone + AudioSegment.silent(duration=1000) + tone).export(self.sa.audio_path, format="wav"), \
                patch("caption_engine._generate_with_retry", side_effect=[
                    cue("மீரா"), cue("மீரா", 15), cue("வரவில்லை", 15)]):
            transcribe_voice([self.sa], engine=Mock())
        self.assertAlmostEqual(self.sa.spoken_cues[1]["start"], 16, delta=.1)

    def test_invalid_short_caption_retries_audio_not_voice_and_ignores_bad_cache(self):
        repair = Mock()
        cache = self.root / "not-a-directory"
        cache.touch()
        with Sine(400).to_audio_segment(duration=1000).export(self.sa.audio_path, format="wav"), \
                patch("caption_engine._generate_with_retry", side_effect=[
                    "[]", cue(self.sa.sentence)]) as ask:
            transcribe_voice([self.sa], engine=Mock(), repair=repair, cache_dir=cache)
        self.assertEqual(ask.call_count, 2)
        self.assertEqual(ask.call_args_list[0].args[2][1].inline_data.data,
                         ask.call_args_list[1].args[2][1].inline_data.data)
        repair.assert_not_called()
        self.assertEqual(self.sa.spoken_cues[0]["text"], self.sa.sentence)

    def test_empty_provider_response_uses_one_more_caption_debit_not_a_pickup(self):
        engine = Mock(model_name="fixture", fallback_models=[])
        engine.client.models.generate_content.side_effect = [Mock(text=None), Mock(text=cue(self.sa.sentence))]
        repair = Mock()
        with Sine(400).to_audio_segment(duration=1000).export(self.sa.audio_path, format="wav"), \
                patch.dict(os.environ, COST_MODE="ZERO_BUDGET", AUTOMATION_STATE_GIT=""), \
                patch("model_routing.STATE_DIR", self.root), patch("free_tier.reserve") as reserve:
            transcribe_voice([self.sa], engine=engine, repair=repair)
        self.assertEqual(reserve.call_count, 2)
        self.assertEqual(self.sa.spoken_cues[0]["text"], self.sa.sentence)
        repair.assert_not_called()

    def test_exact_text_with_uncovered_audio_rejected_before_render(self):
        self.sa.duration_s = 14
        for spans in (((6, 7), (7, 14)), ((0, 1), (7, 14)), ((0, 1), (1, 8))):
            cues = [dict(start=a, end=b, text=word, en="test")
                    for (a, b), word in zip(spans, self.sa.sentence.split())]
            with self.subTest(spans=spans), self.assertRaises(InvalidTranscript):
                _aligned_cues(json.dumps(cues), self.sa)

    def test_story_uses_midpoint_pause_before_spending_a_pickup(self):
        self.sa.duration_s = 21
        audio = (Sine(400).to_audio_segment(duration=8000) + AudioSegment.silent(duration=500)
                 + Sine(400).to_audio_segment(duration=12500))
        repair = Mock()
        with audio.export(self.sa.audio_path, format="wav"), patch("caption_engine._generate_with_retry",
                side_effect=[cue("மீரா வந்தாள்"), cue("மீரா", 8), cue("வரவில்லை", 12)]) as calls:
            transcribe_voice([self.sa], engine=Mock(), repair=repair)
        self.assertEqual(calls.call_count, 3)
        self.assertAlmostEqual(self.sa.spoken_cues[1]["start"], 8.25, delta=.1)
        repair.assert_not_called()

    def test_lossless_retry_keeps_only_the_exact_half_at_original_times(self):
        self.sa.sentence = "மணி சத்தம் கேட்டது மீனா வைத்தாள்"
        self.sa.duration_s = 10
        tone = Sine(400).to_audio_segment(duration=4750)
        left = dict(start=.1, end=4.5, text="மணி சத்தம் கேட்டுது", en="Bell\n\nrang")
        right = dict(start=5.1, end=9.5, text="மீனா வைத்தாள்", en="She placed it")
        with (tone + AudioSegment.silent(duration=500) + tone).export(self.sa.audio_path, format="wav"):
            for index, wrong in enumerate(("குரல்", "மீனா வைத்தான்")):
                first = [left, right]
                first[index] = dict(first[index], text=wrong)
                correction = dict((left, right)[index], start=.1, end=4.5)
                with self.subTest(index=index), patch("caption_engine._generate_with_retry",
                        side_effect=[json.dumps(first), json.dumps([correction])]) as calls:
                    transcribe_voice([self.sa], engine=Mock())
                    self.assertEqual(calls.call_count, 2)
                    for call in calls.call_args_list:
                        prompt, part = call.args[2]
                        self.assertNotIn(self.sa.sentence, prompt)
                        self.assertEqual(part.inline_data.mime_type, "audio/wav")
                        self.assertTrue(part.inline_data.data.startswith(b"RIFF"))
                    self.assertEqual(self.sa.spoken_cues[0]["en"], "Bell rang")
                    self.assertAlmostEqual(self.sa.spoken_cues[1]["start"], 5.1, delta=.02)
                    self.assertEqual(self.sa.spoken_cues[0]["text"], left["text"])
            with patch("caption_engine._generate_with_retry", side_effect=[
                    json.dumps(first), cue("மீனா வைத்தான்")]), self.assertRaises(TranscriptMismatch):
                transcribe_voice([self.sa], engine=Mock())
            # Both ends match but words are absent at the cut. Neither half is trustworthy.
            with patch("caption_engine._generate_with_retry", side_effect=[
                    json.dumps([dict(left, text="மணி"), right]), cue("மணி"), cue("மீனா வைத்தாள்")]) as calls, \
                    self.assertRaises(TranscriptMismatch):
                transcribe_voice([self.sa], engine=Mock())
            self.assertEqual(calls.call_count, 3)

    def test_run_243_rechecks_only_merged_phrase_between_pauses(self):
        self.sa.sentence = "மணி சத்தம் கேட்டது மீனா கழற்றிய ஃபியூஸ் இப்போது மாமா கையில் பதில் இல்லை"
        self.sa.duration_s = 10
        tone = Sine(400).to_audio_segment(duration=3000)
        pause = AudioSegment.silent(duration=500)
        audio = tone + pause + tone + pause + tone
        first = [dict(start=.1, end=2.9, text="மணி சத்தம் கேட்டது", en="The bell rang"),
                 dict(start=3.6, end=6.4, text="மீனா கழற்றிய பூசிப்போத்து", en="Unclear"),
                 dict(start=7.1, end=9.9, text="மாமா கையில் பதில் இல்ல", en="In his hand. No answer.")]
        with audio.export(self.sa.audio_path, format="wav"):
            for phrase in ("மீனா கழற்றிய ஃபியூஸ் இப்போது", "மீனா கழற்றிய பூசிப்போத்து"):
                with self.subTest(phrase=phrase), patch("caption_engine._generate_with_retry", side_effect=[
                        json.dumps(first), cue(phrase)]) as calls:
                    if "பூசிப்போத்து" in phrase:
                        with self.assertRaises(TranscriptMismatch):
                            transcribe_voice([self.sa], engine=Mock())
                    else:
                        transcribe_voice([self.sa], engine=Mock())
                        self.assertAlmostEqual(self.sa.spoken_cues[1]["start"], 3.25, delta=.02)
                        self.assertEqual(self.sa.spoken_cues[0], first[0])
                        self.assertEqual(self.sa.spoken_cues[-1], first[-1])
                    self.assertEqual(calls.call_count, 2)
                    prompt = calls.call_args.args[2][0]
                    self.assertIn("3.500 seconds", prompt)
                    self.assertNotIn("ஃபியூஸ்", prompt)

    def test_run_246_long_dispute_splits_at_middle_and_keeps_verified_suffix(self):
        self.sa.duration_s = 28.21
        self.sa.sentence = "மணி சத்தம் கேட்டது மீனா வந்தாள் நேரம்"
        first = [dict(start=.1, end=4, text="வேறு சத்தம்", en="Another sound"),
                 dict(start=5, end=10, text="கேட்டது", en="Heard"),
                 dict(start=15, end=19, text="மீரா", en="Meera"),
                 dict(start=20, end=25, text="வந்தாள்", en="Arrived"),
                 dict(start=26.5, end=28, text="நேரம்", en="Time")]
        with Sine(400).to_audio_segment(duration=28210).export(self.sa.audio_path, format="wav"), \
                patch("caption_engine.detect_silence", return_value=[[14335, 14780], [25869, 26261]]), \
                patch("caption_engine._generate_with_retry", side_effect=[
                    json.dumps(first), cue("மணிசத்தம் கேட்டது", 14), cue("மீனா வந்தாள்", 11)]) as calls:
            transcribe_voice([self.sa], engine=Mock())
        self.assertEqual(calls.call_count, 3)
        self.assertAlmostEqual(self.sa.spoken_cues[1]["start"], 14.557)
        self.assertEqual(self.sa.spoken_cues[-1], first[-1])

    def test_run_284_guides_story_delivery_without_accepting_dropped_endings(self):
        line = "இந்தக் கயிறை இழுத்தால் மணி அடிக்கும்."
        self.sa.sentence = line
        for pickup in (False, True):
            style = delivery_style("Story", "story", line, pickup=pickup)
            self.assertIn("இந்தக்", style)
            self.assertIn("கயிறை", style)
            self.assertIn("இழுத்தால்", style)
        self.assertNotIn("இழுத்தால்", delivery_style("Story", "story", "மணி அடிக்கும்."))
        self.assertNotIn("இழுத்தால்", delivery_style("Hook", "short", line))
        for changed in ("இந்த கயிரை இழுத்தால்", "இந்த கயிரை இழுத்தா",
                        "இந்த கயிறை இழுத்தா", "இந்தக் கயிறை இழுத்தா"):
            with self.subTest(changed=changed), self.assertRaises(TranscriptMismatch):
                _aligned_cues(cue(changed + " மணி அடிக்கும்."), self.sa)
        self.assertEqual(_aligned_cues(cue(line), self.sa)[0]["text"], line)

    def test_run_280_dialogue_pickup_keeps_pause_and_rechecks_every_word(self):
        left = "அது ஒரு மெல்லிய பருத்திக் கயிறு."
        line = "மின்சாரம் இல்லாமல் மணி எப்படி ஒலிக்கிறது என்று புரிகிறது."
        right = "ஆனால் கயிறை இழுப்பது யார்?’"
        self.sa.sentence = f"{left} ‘{line} {right}"
        self.sa.duration_s = 12
        pause = AudioSegment.silent(360, frame_rate=24000)
        tone = Sine(330, sample_rate=24000)
        original = (tone.to_audio_segment(duration=3930) + pause + tone.to_audio_segment(duration=3410)
                    + pause + tone.to_audio_segment(duration=3940))
        def speak(text, path, section, pickup):
            self.assertEqual(text, line)
            with tone.to_audio_segment(duration=3200).export(path, format="wav"):
                pass
            return self.root / "retake.wav"
        tts = TTSEngine.__new__(TTSEngine)
        tts._narrator = Mock(purpose="story")
        tts._narrator.synthesize.side_effect = speak
        def transcript(heard, end):
            return json.dumps([dict(start=.1, end=3.9, text=left, en="A cotton cord."),
                               dict(start=4.3, end=end-4.2, text=heard, en="The bell."),
                               dict(start=end-3.9, end=end-.1, text=right, en="Who pulled it?")])
        def recognize(*args, **kwargs):
            if not self.sa.pickup:
                if ask.call_count == 1:
                    return transcript(line.replace("மின்சாரம்", "மின்னாரம்"), 12)
                return cue(line.replace("ஒலிக்கிறது", "ஒளிகிறது"), 3.5)
            with self.sa.audio_path.open("rb") as stream:
                joined = AudioSegment.from_wav(stream)
            self.assertEqual(joined[:3900].raw_data, original[:3900].raw_data)
            self.assertEqual(joined[-3900:].raw_data, original[-3900:].raw_data)
            self.assertEqual(joined[-4160:-3940].rms, 0)
            return transcript(line, self.sa.duration_s)
        with original.export(self.sa.audio_path, format="wav"), \
                patch("caption_engine._generate_with_retry", side_effect=recognize) as ask:
            transcribe_voice([self.sa], engine=Mock(), repair=tts.repair_chapter)
        self.assertEqual(ask.call_count, 3)
        self.assertEqual(self.sa.spoken_cues[1]["text"], line)
        for changed in ("மின்சாரம் இல்லாமல் மணி எப்படி ஒலிக்கிறதுன்னு புரியுது",
                        "மின்னசாரம் இல்லாம மணி எப்படி ஒலிக்கிறதுன்னு புரியறது"):
            with self.assertRaises(TranscriptMismatch):
                _aligned_cues(transcript(changed, self.sa.duration_s), self.sa)

    def test_run_273_repairs_only_the_sentence_between_verified_pauses(self):
        prefix = "கயிறு கீழே சென்றது."
        middle = "மறுபக்கம் யாரோ இழுத்தார்கள்."
        suffix = "மீனா விடவில்லை."
        self.sa.sentence = f"{prefix} {middle} {suffix}"
        self.sa.duration_s = 10
        pause = AudioSegment.silent(duration=500, frame_rate=44100)
        original = (Sine(220).to_audio_segment(duration=3750) + pause +
                    Sine(330).to_audio_segment(duration=1500) + pause +
                    Sine(550).to_audio_segment(duration=3750))
        replacement = Sine(440).to_audio_segment(duration=1700)
        def speak(text, path, section, pickup):
            self.assertEqual((text, section, pickup), (middle, "Story", True))
            with replacement.export(path, format="wav"):
                pass
            return self.root / "replacement.wav"

        tts = TTSEngine.__new__(TTSEngine)
        tts._narrator = Mock(purpose="story")
        tts._narrator.synthesize.side_effect = speak
        left = dict(start=.1, end=3.7, text=prefix, en="The cord went down.")
        right = dict(start=6.3, end=9.9, text=suffix, en="Meena held on.")
        wrong = dict(start=4.3, end=5.7, text="மறுபக்கம் யாரோ இழுிறார்கள்", en="Wrong")
        fixed = dict(start=4.1, end=5.6, text=middle, en="Someone pulled.")
        with original.export(self.sa.audio_path, format="wav"), patch(
                "caption_engine._generate_with_retry", side_effect=[
                    json.dumps([left, wrong, right]), cue("மறுபக்கம் யாரும் இழுத்தார்கள்", 1.9),
                    json.dumps([left, fixed, dict(right, start=6, end=9.6)])]) as ask:
            transcribe_voice([self.sa], engine=Mock(), repair=tts.repair_chapter)
        self.assertEqual(ask.call_count, 3)
        self.assertEqual(self.sa.spoken_cues[1], fixed)
        with self.sa.audio_path.open("rb") as stream:
            joined = AudioSegment.from_wav(stream)
        self.assertAlmostEqual(self.sa.duration_s, 9.7, delta=.02)
        self.assertEqual(joined[:3700].raw_data, original[:3700].raw_data)
        self.assertEqual(joined[-3700:].raw_data, original[-3700:].raw_data)

    def test_run_262_repairs_only_the_disputed_ending_then_checks_the_joined_wav(self):
        prefix = "முதல் முறையாக ரவி மாமா அவள் கண்களைப் பார்த்தார்."
        warning = "‘மீனா, அந்த முடிச்சை அவிழ்க்க வேண்டாம்.’"
        self.sa.sentence = prefix + " " + warning
        self.sa.duration_s = 10
        original = (Sine(220).to_audio_segment(duration=6750) +
                    AudioSegment.silent(duration=500, frame_rate=44100) +
                    Sine(330).to_audio_segment(duration=2750))
        replacement = Sine(440).to_audio_segment(duration=2500)
        def speak(text, path, section, pickup):
            with replacement.export(path, format="wav"):
                pass
            return self.root / "replacement.wav"

        tts = TTSEngine.__new__(TTSEngine)
        tts._narrator = Mock(purpose="story")
        tts._narrator.synthesize.side_effect = speak
        left = dict(start=.1, end=6.7, text=prefix, en="Ravi looked into her eyes.")
        wrong = dict(start=7.3, end=9.9, text="மீனா அந்த முடிச்சு அவளுக்காத", en="Wrong")
        for final in (warning, "மீனா அந்த முடிச்சை அவிழ்க்க"):
            self.sa.pickup = False
            self.sa.duration_s = 10
            tts._narrator.synthesize.reset_mock()
            last = dict(start=7.1, end=9.4, text=final, en="Do not untie it.")
            with self.subTest(final=final), original.export(self.sa.audio_path, format="wav"), \
                    patch("caption_engine._generate_with_retry", side_effect=[
                        json.dumps([left, wrong]), cue("மீனா அந்த முடிச்சு அவிழ்க்காத", 2.9),
                        json.dumps([left, last]), cue(final, 2.4)]) as ask:
                if final == warning:
                    transcribe_voice([self.sa], engine=Mock(), repair=tts.repair_chapter)
                    self.assertEqual(self.sa.spoken_cues, [left, last])
                else:
                    with self.assertRaises(TranscriptMismatch):
                        transcribe_voice([self.sa], engine=Mock(), repair=tts.repair_chapter)
                    self.assertFalse(self.sa.spoken_cues)
                tts._narrator.synthesize.assert_called_once()
                self.assertEqual(tts._narrator.synthesize.call_args.args[0], warning)
                self.assertEqual(ask.call_count, 3 if final == warning else 4)
                self.assertNotIn(warning, ask.call_args.args[2][0])
                with self.sa.audio_path.open("rb") as f:
                    joined = AudioSegment.from_wav(f)
                self.assertEqual(joined[:6700].raw_data, original[:6700].raw_data)
                self.assertEqual(joined[-2400:].raw_data, replacement[-2400:].raw_data)
                self.assertAlmostEqual(self.sa.duration_s, 9.5, delta=.02)

    def test_run_259_dispute_keeps_reveal_and_rechecks_three_short_spans(self):
        self.sa.duration_s = 34.47
        self.sa.sentence = "மூன்றாவது மணி தேநீரில் கயிறை இழுத்தாள் முடிச்சு விரல்களில் சிக்கியது அவிழ்க்காதே"
        cues = [dict(start=a, end=b, text=text, en="fixture") for a, b, text in [
            (.1, 1.2, "மூன்றாவது மணி"), (1.5, 9, "தேனீரில் மீரா"),
            (9.4, 18, "இழுத்தாள் முடிச்சு"), (18.5, 28, "விரல் வலியில் சிக்கியது"),
            (28.6, 33, "அவிழ்க்காதே")]]
        pauses = [[1200, 1580], [9000, 9400], [18000, 18500], [28300, 28590]]
        with Sine(400).to_audio_segment(duration=34470).export(self.sa.audio_path, format="wav"), \
                patch("caption_engine.detect_silence", return_value=pauses), \
                patch("caption_engine._generate_with_retry", side_effect=[
                    json.dumps(cues), cue("தேனீரில் கயிற்றை", 7), cue("இழுத்தாள் முடிச்சு", 9),
                    cue("விரல்களில் சிக்கியது", 10)]) as calls:
            transcribe_voice([self.sa], engine=Mock())
        self.assertEqual(calls.call_count, 4)
        self.assertEqual(self.sa.spoken_cues[0], cues[0])
        self.assertEqual(self.sa.spoken_cues[-1], cues[-1])

    def test_run_249_pickup_repairs_split_translation_without_replacing_speech(self):
        self.sa.pickup = True
        self.sa.duration_s = 10
        self.sa.sentence = "பருத்திக் கயிறு முதல் முறையாக ரவி மாமா அவள் கண்களைப் பார்த்தார்"
        heard = "முதல் முறையா ரவி மாமா அவள் கண்களை பார்த்தார்"
        left = dict(start=.1, end=4.8, text="பருத்தி கயிறு", en="Cotton rope")
        right = dict(start=.1, end=4.7, text=heard, en="ரவி looked at her")
        tone = Sine(400).to_audio_segment(duration=4750)
        repair = Mock()
        translation = "For the first time, Uncle Ravi looked into her eyes."
        with (tone + AudioSegment.silent(duration=500) + tone).export(self.sa.audio_path, format="wav"), \
                patch("caption_engine._generate_with_retry", side_effect=[
                    "[]", json.dumps([left]), json.dumps([right]),
                    json.dumps([dict(id=0, text=translation)])]) as ask:
            transcribe_voice([self.sa], engine=Mock(), repair=repair)
        self.assertEqual([c.kwargs["route_kind"] for c in ask.call_args_list],
                         ["spoken_captions"] * 3 + ["captions"])
        self.assertIn(heard, ask.call_args.args[2])
        self.assertNotIn(self.sa.sentence, ask.call_args.args[2])
        self.assertEqual(self.sa.spoken_cues[0], left)
        self.assertEqual(self.sa.spoken_cues[1]["text"], heard)
        self.assertEqual(self.sa.spoken_cues[1]["en"], translation)
        self.assertAlmostEqual(self.sa.spoken_cues[1]["start"], 5.1, delta=.02)
        repair.assert_not_called()

    def test_long_recognized_phrase_keeps_exact_words_span_and_strict_cache(self):
        self.sa.sentence = "முதல் முறையாக ரவி மாமா அவள் கண்களைப் பார்த்தார் அந்த முடிச்சை அவிழ்க்காதே"
        self.sa.duration_s = 6
        raw = json.dumps([dict(start=.25, end=5.75, text=self.sa.sentence, en="Whole translation")])
        translated = json.dumps([dict(id=i, text=f"Page {i}") for i in range(3)])
        cache = self.root / "captions"
        with Sine(400).to_audio_segment(duration=6000).export(self.sa.audio_path, format="wav"), \
                patch("caption_engine._generate_with_retry", side_effect=[raw, translated]) as ask:
            transcribe_voice([self.sa], engine=Mock(), cache_dir=cache)
            transcribe_voice([self.sa], engine=Mock(), cache_dir=cache)
        self.assertEqual(ask.call_count, 2)
        pages = self.sa.spoken_cues
        self.assertEqual(" ".join(c["text"] for c in pages), self.sa.sentence)
        self.assertEqual((pages[0]["start"], pages[-1]["end"]), (.25, 5.75))
        self.assertTrue(all(a["end"] == b["start"] for a, b in zip(pages, pages[1:])))
        self.assertTrue(all(len(c["text"].split()) <= 4 for c in pages))
        self.assertEqual([c["en"] for c in pages], ["Page 0", "Page 1", "Page 2"])
        with self.assertRaises(InvalidTranscript):
            _aligned_cues(raw, self.sa)

    def test_translation_cannot_fix_changed_speech_or_cache_invalid_english(self):
        self.sa.sentence = "மறுபக்கம் யாரோ இழுத்தார்கள்"
        self.sa.pickup = True
        cache = self.root / "captions"
        with Sine(400).to_audio_segment(duration=1000).export(self.sa.audio_path, format="wav"):
            for heard, error in (("மறுபக்கம் யாரோ இடித்தார்கள்", TranscriptMismatch),
                                 (self.sa.sentence, InvalidTranscript)):
                raw = json.dumps([dict(start=0, end=.9, text=heard)])
                with self.subTest(heard=heard), patch("caption_engine._generate_with_retry",
                        side_effect=[raw, json.dumps([dict(id=0, text="தமிழ்")])]) as ask:
                    with self.assertRaises(error):
                        transcribe_voice([self.sa], engine=Mock(), cache_dir=cache)
                    self.assertEqual(ask.call_count, 1 if error is TranscriptMismatch else 2)
                    self.assertFalse(self.sa.spoken_cues)
                    self.assertFalse(list(cache.glob("*.json")))

    def test_romanized_tamil_rechecks_audio_without_prompting_with_script(self):
        self.sa.sentence = "மணி அடிச்சது மீனா வந்தாள்"
        repair = Mock()
        with Sine(400).to_audio_segment(duration=1000).export(self.sa.audio_path, format="wav"), \
                patch("caption_engine._generate_with_retry", side_effect=[
                    cue("money adichadhu meena vandhaal"), cue(self.sa.sentence)]) as ask:
            transcribe_voice([self.sa], engine=Mock(), repair=repair)
        repair.assert_not_called()
        retry = ask.call_args.args[2]
        self.assertNotIn(self.sa.sentence, retry[0])
        self.assertEqual(retry[1].inline_data.mime_type, "audio/wav")
        self.assertEqual(self.sa.spoken_cues[0]["text"], self.sa.sentence)

    def test_script_retry_cannot_approve_changed_name(self):
        self.sa.sentence = "மணி அடிச்சது மீனா வந்தாள்"
        with Sine(400).to_audio_segment(duration=1000).export(self.sa.audio_path, format="wav"), \
                patch("caption_engine._generate_with_retry", side_effect=[
                    cue("money adichadhu meena vandhaal"), cue("மணி அடிச்சது மீரா வந்தாள்")]), \
                self.assertRaises(TranscriptMismatch):
            transcribe_voice([self.sa], engine=Mock())
        self.assertFalse(self.sa.spoken_cues)

    def test_redacted_diff(self):
        diff = comparison("மீரா 20", "மீரா மீரா 21")
        self.assertEqual(diff["expected_numbers"], ["20"])
        self.assertEqual(diff["heard_numbers"], ["21"])
        self.assertNotIn("sensitive", json.dumps(comparison("test", "https://sensitive.example/?token=secret")))
