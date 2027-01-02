"""Offline regression checks for the bilingual motion-video contract."""

import json
import os
import base64
import subprocess
from io import BytesIO
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pydub import AudioSegment
from pydub.generators import Sine

from caption_engine import caption_pages, translate_captions, write_srt
from tts_engine import SentenceAudio, TTSEngine, _master_voice
from visual_engine import require_motion_coverage, require_motion_source, _pick_best_video_file
from natural_speech import GeminiNarrator, delivery_style, select_narration_profile
from render_review import playback_proxies
from shorts_engine import _vertical_caption_pages
from video_engine import _camera_filter
from resilience import RejectedOutput, WaitingForProvider


def director_response(scenes):
    return json.dumps(dict(shots=[dict(scene=i, action=s["narration"], aligned=True,
        visual_value=True, animation=True, transition=True, language=True, fix="") for i,s in enumerate(scenes)]))


class RenderContracts(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch("model_routing.STATE_DIR", Path(directory.name)))

    def test_stereo_pass_cannot_hide_a_clipped_fold_down(self):
        def result(lufs, peak):
            return SimpleNamespace(stderr=json.dumps(dict(input_i=str(lufs), input_tp=str(peak))))

        for name, index in (("tv_mono", 1), ("phone_mono", 2)):
            readings = [result(-15.48, -1.73), result(-18.68, -2.5), result(-19.85, -2.3)]
            readings[index] = result(-19, .13)
            with self.subTest(name=name), patch("render_review.subprocess.run", side_effect=readings), \
                    self.assertRaisesRegex(ValueError, name):
                playback_proxies("test.mp4")

    def test_recognized_speech_keeps_silence_and_rejects_wrong_transcript(self):
        from caption_engine import _aligned_cues
        sa = SentenceAudio("இது ஒரு test", Path("unused"), 2, 0, "Hook", gap_after_s=.2)
        cue = dict(start=.25, end=1.75, text=sa.sentence, en="This is a test.")
        sa.spoken_cues = _aligned_cues(json.dumps([cue]), sa)
        pages = caption_pages(sa)
        self.assertEqual([p for p, _ in pages], ["", sa.sentence, ""])
        self.assertAlmostEqual(sum(t for _, t in pages), 2.2)
        with self.assertRaisesRegex(ValueError, "disagrees"):
            _aligned_cues(json.dumps([{**cue, "text":"Different speech entirely"}]), sa)
        with self.assertRaisesRegex(ValueError, "timing"):
            _aligned_cues(json.dumps([cue, cue]), sa)

    def test_caption_recovery_after_quota_invalid_cues_and_missing_model(self):
        from unittest.mock import Mock
        from caption_engine import transcribe_voice
        def http(code):
            err = RuntimeError("fixture")
            err.code = code
            return err
        cue = dict(start=1, end=2, text="ஒரு", en="One")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "speech.wav"
            tone = Sine(330).to_audio_segment(duration=15500)
            with path.open("wb") as f:
                (tone + AudioSegment.silent(duration=1000) + tone).export(f, format="wav")
            sa = SentenceAudio("ஒரு test", path, 32, 0, "Hook")
            engine = Mock(model_name="primary", fallback_models=["backup","missing"])
            engine.client.models.generate_content.side_effect = [
                http(429), SimpleNamespace(text=json.dumps([{**cue, "end":40}])), http(404),
                SimpleNamespace(text=json.dumps([{**cue, "end":15}])),
                SimpleNamespace(text=json.dumps([{**cue, "end":15, "text":"test", "en":"Test"}]))]
            repair = Mock()
            transcribe_voice([sa], engine=engine, repair=repair)
            self.assertEqual([c["text"] for c in sa.spoken_cues], ["ஒரு", "test"])
            self.assertAlmostEqual(sa.spoken_cues[1]["start"], 17, delta=.1)
            repair.assert_not_called()

    def test_finished_video_review_rejects_one_low_score_or_defect(self):
        from render_review import verdict, DIMENSIONS
        scores = {k: {"score": 9, "observation": "0:03 clear transition"} for k in DIMENSIONS}
        self.assertEqual(verdict(json.dumps(dict(scores=scores, defects=[])))["scores"], scores)
        with self.assertRaisesRegex(ValueError, "identity changes"):
            verdict(json.dumps(dict(scores=scores, defects=["0:12 identity changes"])))
        scores["pronunciation"]["score"] = 8.9
        with self.assertRaisesRegex(ValueError, "pronunciation"):
            verdict(json.dumps(dict(scores=scores, defects=[])))

    def test_review_file_outages_wait_without_masking_a_veto(self):
        from render_review import review_export
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"vertical.mp4"
            path.write_bytes(b"review fixture")
            captions = path.with_suffix(".ta.srt")
            captions.write_text("test")
            files = Mock()
            unavailable = RuntimeError("temporary provider failure")
            unavailable.code = 503
            with patch("render_review.check_scene_motion"), patch("render_review.check_encoding", return_value=60), \
                    patch("render_review.playback_proxies", return_value={}), patch("render_review.before_upload"), \
                    patch("render_review.GeminiEngine") as engine, patch("render_review.time.sleep"), \
                    patch("render_review._generate_with_retry", side_effect=RejectedOutput("quality veto")) as score:
                engine.return_value.client.files = files
                files.upload.side_effect = unavailable
                with self.assertRaises(WaitingForProvider):
                    review_export(path, "vertical", {}, captions)
                files.delete.assert_not_called()
                files.upload.side_effect = None
                files.upload.return_value.state.name = "PROCESSING"
                files.get.side_effect = unavailable
                with self.assertRaises(WaitingForProvider):
                    review_export(path, "vertical", {}, captions)
                files.delete.assert_called_once()
                score.assert_not_called()
                files.upload.return_value.state.name = "ACTIVE"
                files.delete.side_effect = unavailable
                with self.assertRaisesRegex(RejectedOutput, "quality veto"):
                    review_export(path, "vertical", {}, captions)

    def test_malformed_av_scorecard_can_fail_over_but_valid_veto_is_final(self):
        from unittest.mock import Mock
        from render_review import DIMENSIONS, review_export
        score = {k: dict(score=9, observation="fixture") for k in DIMENSIONS}
        score["editing"]["score"] = 8
        with tempfile.TemporaryDirectory() as tmp:
            path, captions = Path(tmp)/"vertical.mp4", Path(tmp)/"vertical.ta.srt"
            path.write_bytes(b"review fixture")
            captions.write_text("captions")
            engine = Mock(model_name="p", fallback_models=["b", "another"])
            engine.client.files.upload.return_value.state.name = "ACTIVE"
            engine.client.models.generate_content.side_effect = [SimpleNamespace(text='{}'),
                SimpleNamespace(text=json.dumps({"scores":score, "defects":["private example"]}))]
            with patch("render_review.check_scene_motion"), patch("render_review.check_encoding", return_value=46), \
                    patch("render_review.playback_proxies", return_value={}), \
                    patch("render_review.GeminiEngine", return_value=engine), self.assertRaisesRegex(ValueError, "editing"):
                review_export(path, "vertical", {}, captions)
            self.assertEqual(engine.client.models.generate_content.call_count, 2)
            rejected = path.with_suffix(".rejected.json").read_text()
            self.assertNotIn("private example", rejected)
            self.assertEqual(json.loads(rejected)["failed_scores"], {"editing":8})

    def test_editorial_gate_rechecks_real_revision_and_vetoes_unsupported_claim(self):
        from editorial_review import approve, CRITERIA
        scores = dict.fromkeys(CRITERIA, 9)
        ok = dict(scores=scores, fixes=[], warnings=[], unsupported_claims=[])
        weak = dict(ok, scores=dict(scores, hook_strength=8.4))
        veto = dict(ok, unsupported_claims=["Opening date lacks evidence"])
        args = (None, "documentary", {"script": "first"}, {"evidence": ["fixture"]})
        with patch("editorial_review.request", side_effect=[json.dumps(weak), json.dumps(ok)]) as audit:
            draft, result = approve(*args, lambda *_: {"script": "revised"}, factual=True)
            self.assertEqual((audit.call_count, draft["script"], result["status"]), (2, "revised", "APPROVED"))
        with patch("editorial_review.request", side_effect=[json.dumps(veto)] * 2):
            with self.assertRaisesRegex(ValueError, "withheld"):
                approve(*args, lambda *_: {"script": "revised"}, factual=True)
        with patch("editorial_review.request", return_value=json.dumps(weak)):
            with self.assertRaisesRegex(ValueError, "did not change"):
                approve(*args, lambda old, _: old, factual=True)

    def test_short_repairs_bad_beats_then_fixes_planning_metadata_before_review(self):
        from datetime import date
        from editorial_review import CRITERIA
        from fact_short import BEATS, _produce_topic
        urls = ["https://example.org", "https://example.net"]
        topic = dict(category="Science", evidence=[dict(note=f"Example mechanism {word}.", sources=[url])
                     for word,url in zip(("opens", "moves"), urls)], sources=urls)
        questions = ["எப்படி இது?", "ஏன் இங்கே?", "அடுத்து என்ன?", "என்ன தெரிகிறது?", "புரிந்ததா?"]
        scenes = []
        for i, beat in enumerate(BEATS):
            scene = dict.fromkeys(("visual_prompt", "camera", "visual_style", "visual_query",
                                   "overlay_text", "music", "sound_effect", "transition"), "direction")
            scenes.append(dict(scene, beat=beat, duration_seconds=3, narration=questions[i], evidence_ids=[0,1]))
        sheet = dict(topic="Example", why_interesting="Puzzle", hooks=["எப்படி இது!", "Why?", "Which?"],
                     titles=["A", "B", "C"], part_title="B", thumbnail_text="A clue", caption="Example",
                     hashtags=["Science"], scenes=scenes)
        bad = dict(sheet, scenes=[*scenes[:-1], dict(scenes[-1], beat="surprise")])
        good = dict(scores=dict.fromkeys(CRITERIA, 9), fixes=[], warnings=[], unsupported_claims=[])
        engine = SimpleNamespace(client=None, model_name="fixture", fallback_models=[])
        checks = dict(checks=[dict(scene=i, status="supported", issues=[], sources=[0,1]) for i in range(len(scenes))])
        with patch("fact_short._generate_with_retry", side_effect=[json.dumps(bad), json.dumps(sheet)]) as ask, \
                patch("editorial_review.request", side_effect=[json.dumps(good), json.dumps(checks), director_response(scenes)]) as audit, \
                patch("fact_short._render", side_effect=lambda script: script):
            result = _produce_topic(engine, topic, date.today(), {})
        self.assertIn("Expected ordered beats", ask.call_args.args[2])
        reviewed = json.loads(audit.call_args_list[0].args[1].split("\nDATA:")[1])[-1]
        self.assertEqual(reviewed["scenes"], result["scenes"])
        self.assertEqual(reviewed["hooks"][0], scenes[0]["narration"])
        self.assertEqual(reviewed["scenes"][0]["duration_seconds"], 1.5)
        self.assertAlmostEqual(sum(s["duration_seconds"] for s in reviewed["scenes"]), 45, places=1)

    def test_pilot_second_revision_preserves_direction_and_never_overrides_veto(self):
        import first_season
        import pilot_motion
        from editorial_review import CRITERIA, review_vertical
        from instagram_story_engine import _check_directed_episode
        pilot = pilot_motion.direct(dict(first_season.pilot(), series_id="third-bell-s1"))
        good = dict(scores=dict.fromkeys(CRITERIA, 9), fixes=[], warnings=[], unsupported_claims=[])
        weak = json.dumps(dict(good, fixes=["Strengthen scene one"]))
        def edit(prefix):
            fields = {k: pilot[k] for k in ("part_title", "caption", "hashtags", "thumbnail_text", "teaser", "hook")}
            fields["scenes"] = [dict(narration=s["narration"], overlay_text=s["overlay_text"]) for s in pilot["scenes"]]
            fields["scenes"][0]["narration"] = prefix + fields["scenes"][0]["narration"]
            return json.dumps(fields)
        def review():
            return review_vertical(None, pilot, {"handoff": pilot["continuity_state"]},
                                   lambda s: _check_directed_episode(json.dumps(s), 1), factual=False)
        replies = [weak, edit("One "), weak, edit("Two ")]
        with patch("editorial_review.can_revise_vertical", return_value=True):
            with patch("editorial_review.request", side_effect=replies + [json.dumps(good), director_response(pilot["scenes"])]):
                result = review()
            self.assertTrue(pilot_motion.matches(result))
            self.assertEqual(result["scenes"][0]["camera"], pilot["scenes"][0]["camera"])
            self.assertEqual(result["continuity_state"], pilot["continuity_state"])
            self.assertTrue(result["hook"].startswith("Two "))
            with patch("editorial_review.request", side_effect=replies + [weak]), self.assertRaisesRegex(ValueError, "withheld"):
                review()

    def test_hook_pacing_preserves_pitch_and_rejects_large_misses(self):
        from tts_engine import HookTimingError, _fit_hook
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "hook.wav"
            for ms in (970, 2080, 2700):
                with path.open("wb") as f:
                    Sine(440).to_audio_segment(duration=ms).export(f, format="wav")
                if ms == 2700:
                    with self.assertRaises(HookTimingError):
                        _fit_hook(path, ms / 1000)
                    continue
                seconds = _fit_hook(path, ms / 1000)
                with path.open("rb") as f:
                    audio = AudioSegment.from_wav(f)
                self.assertTrue(1 <= seconds <= 2)
                self.assertEqual(len(audio), round(seconds * 1000))
                samples = audio.get_array_of_samples()
                cycles = sum(a < 0 <= b for a, b in zip(samples, samples[1:]))
                self.assertAlmostEqual(cycles / seconds, 440, delta=4)

    def test_short_requires_supported_recent_event_not_just_recent_article(self):
        from datetime import date
        from fact_short import BEATS, validate_sheet
        today = date(2026, 12, 13)
        topic = {"category": "Trending Topics", "evidence": [{"note": "Event 2026-12-10, published 2026-12-11."}]}
        scenes = [dict.fromkeys(("visual_prompt", "camera", "visual_style", "visual_query",
                                 "overlay_text", "music", "sound_effect", "transition"), "direction")
                  for _ in BEATS]
        for i, (sc, beat) in enumerate(zip(scenes, BEATS)):
            sc.update(beat=beat, duration_seconds=2 if not i else 10, narration=f"எப்படி {i}?", evidence_ids=[0])
        sheet = dict(topic="Example", why_interesting="Puzzle", hooks=["எப்படி 0?", "Why?", "Which?"],
                     titles=["A", "B", "C"], part_title="B", thumbnail_text="A clue", caption="Example",
                     hashtags=["Science"], scenes=scenes, event_date="2026-12-10", publication_date="2026-12-11",
                     event_date_evidence_id=0, publication_date_evidence_id=0)
        validate_sheet(sheet, topic, today)
        with self.assertRaisesRegex(ValueError, "distinct hooks"):
            validate_sheet(dict(sheet, hooks=["எப்படி 0?", "எப்படி 0!", "Why?"]), topic, today)
        with self.assertRaisesRegex(ValueError, "new narration"):
            validate_sheet(dict(sheet, scenes=[*scenes[:-1], dict(scenes[-1], narration=scenes[1]["narration"])]),
                           topic, today)
        topic["evidence"][0]["note"] += " Earlier event 2025-12-10."
        with self.assertRaisesRegex(ValueError, "Recent date"):
            validate_sheet({**sheet, "event_date":"2025-12-10"}, topic, today)
        scenes[2]["evidence_ids"] = []
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            validate_sheet(sheet, topic, today)

    def test_malformed_editorial_response_retried_once_without_erasing_valid_veto(self):
        from unittest.mock import Mock
        from editorial_review import approve, CRITERIA, MalformedScorecard
        good = dict(scores=dict.fromkeys(CRITERIA, 9), fixes=[], warnings=[], unsupported_claims=[])
        invalid = json.dumps({**good, "warnings": None})
        def review(engine, prompt, **opts):
            raw = next(responses)
            self.assertEqual(set(opts["response_schema"]["required"]), set(good))
            opts["validate_response"](raw)
            return raw
        revise = Mock(return_value={"script":"corrected"})
        with patch("editorial_review.request", side_effect=review) as ask:
            responses = iter([invalid, json.dumps({**good, "unsupported_claims":["unsupported cause"]}), json.dumps(good)])
            draft, receipt = approve(None, "fiction", {"script":"old"}, {}, revise, factual=False)
            self.assertEqual((draft, receipt["status"], ask.call_count), ({"script":"corrected"}, "APPROVED", 3))
            revise.assert_called_once()
            responses = iter([invalid, invalid])
            with self.assertRaisesRegex(MalformedScorecard, "warnings"):
                approve(None, "fiction", {}, {}, revise, factual=False)

    def test_reference_first_question_requires_independent_selection_and_records_only_accepted_lead(self):
        from unittest.mock import Mock
        from gemini_engine import GeminiEngine
        from resilience import RejectedOutput
        engine = GeminiEngine.__new__(GeminiEngine)
        engine.model_name, engine.fallback_models, engine.client = "primary", [], Mock()
        engine.used_topics, engine._save_used_topics = ["old lead"], Mock()
        pages = [dict(title=f"Page {i}", url=f"https://example.org/{i}",
                      sentences=[f"Recorded example {i}a.", f"Recorded example {i}b."]) for i in (1, 2)]
        question = "How does the recorded example work?"
        with patch("gemini_engine.fetch_pages", return_value=pages) as fetch, \
                patch("gemini_engine._generate_with_retry", side_effect=[
                    "Example subject", question, "[]", "Example subject", question, "[[0,0],[0,1],[1,0],[1,1]]"]) as ask:
            with self.assertRaisesRegex(RejectedOutput, "abstained"):
                engine.reference_first_short("Everyday science")
            engine._save_used_topics.assert_not_called()
            out = engine.reference_first_short("Everyday science")
            self.assertIn("Recorded example 1a.", ask.call_args_list[1].args[2])
            self.assertIn(question, ask.call_args_list[2].args[2])
            self.assertEqual((out["topic"], len(out["evidence"]), fetch.call_count), (question, 4, 2))
            self.assertEqual(engine.used_topics, ["old lead", question])
            with self.assertRaisesRegex(RejectedOutput, "Current-event"):
                engine.reference_first_short("Trending Topics")

    def test_pitch_guides_question_but_cannot_supply_its_own_answer(self):
        from gemini_engine import GeminiEngine
        from reference_research import InsufficientResearch

        engine = GeminiEngine.__new__(GeminiEngine)
        engine.model_name, engine.fallback_models, engine.client = "primary", [], Mock()
        engine.used_topics = []
        pages = [dict(title=f"Page {i}", url=f"https://example.org/{i}",
                      sentences=[f"Canal location {i}.", f"Opening year {i}."]) for i in (1, 2)]
        pitch = dict(concept="Why does the boat rise?", visual="boat passing a fixed stripe",
                     ending="UNVERIFIED_ANSWER")
        with patch("gemini_engine.fetch_pages", return_value=pages), \
                patch("gemini_engine._generate_with_retry", return_value="NONE") as ask, \
                self.assertRaises(InsufficientResearch):
            engine.reference_first_short("Engineering", subject_hint="canal lock", pitch=pitch)
        self.assertIn(pitch["visual"], ask.call_args_list[0].args[2])
        self.assertNotIn(pitch["ending"], ask.call_args_list[0].args[2])
        self.assertFalse(engine.used_topics)

    def test_research_uses_grounding_links_not_the_generated_bibliography(self):
        from unittest.mock import Mock
        from gemini_engine import GeminiEngine
        engine = GeminiEngine.__new__(GeminiEngine)
        engine.model_name, engine.fallback_models, engine.client = "primary", ["backup"], Mock()
        metadata = SimpleNamespace(grounding_chunks=[SimpleNamespace(web=SimpleNamespace(uri="https://museum.example/item"))],
            grounding_supports=[SimpleNamespace(segment=SimpleNamespace(text=text), grounding_chunk_indices=[0])
                                for text in ("Material", "Dating")])
        call = engine.client.models.generate_content
        call.side_effect = [SimpleNamespace(candidates=[]), SimpleNamespace(candidates=[SimpleNamespace(grounding_metadata=metadata)])]
        topic = engine.research_topic({"topic":"Museum object", "sources":["invented"]})
        self.assertEqual(topic["sources"], ["https://museum.example/item"])
        self.assertEqual([n["note"] for n in topic["evidence"]], ["Material", "Dating"])

    def test_research_outage_uses_retrieved_notes_only_for_evergreen_topics(self):
        from unittest.mock import Mock
        from gemini_engine import GeminiEngine
        from resilience import Manager, WaitingForProvider
        from reference_research import select_notes
        engine = GeminiEngine.__new__(GeminiEngine)
        engine.model_name, engine.fallback_models, engine.client = "primary", ["alternate"], Mock()
        pages = [dict(title=f"Reference {i}", url=f"https://en.wikipedia.org/?curid={i}",
                      sentences=[f"Evidence {i}a.", f"Evidence {i}b."]) for i in (1, 2)]
        pairs = json.dumps([[0,0],[0,1],[1,0],[1,1]])
        engine.client.models.generate_content.side_effect = [SimpleNamespace(text="[[0,0],[0,1],[0,2],[0,3]]"),
                                                            SimpleNamespace(text=pairs)]
        with tempfile.TemporaryDirectory() as tmp, patch("model_routing.STATE_DIR", Path(tmp)), \
                patch.dict(os.environ, AUTOMATION_STATE_GIT=""), patch("gemini_engine.fetch_pages", return_value=pages) as lookup:
            with Manager().transaction() as state:
                Manager.entry(state, "research/primary").update(circuit="BLOCKED", reason="billing")
                Manager.entry(state, "research/alternate").update(circuit="BLOCKED", reason="configuration")
            out = engine.research_topic({"topic":"Steam engines"})
            self.assertEqual(out["sources"], [p["url"] for p in pages])
            self.assertEqual(out["evidence"][2]["note"], "Evidence 2a.")
            with self.assertRaises(WaitingForProvider):
                engine.research_topic({"topic":"Recent event", "category":"Trending Topics"})
            lookup.assert_called_once_with("Steam engines")
        with self.assertRaises(ValueError):
            select_notes(pairs.replace("[0, 0]", "[-1, 0]"), pages)

    def test_held_trend_replaces_lead_once_but_operator_shutdown_does_not(self):
        from unittest.mock import Mock
        from generate_once import _editorial_plan
        from resilience import RoutesExhausted, WaitingForProvider
        engine = Mock()
        engine.generate_topic.return_value = {"category":"Trending Topics"}
        engine.research_topic.side_effect = [RoutesExhausted("research", None), {"topic":"different evergreen"}]
        engine.generate_script.side_effect = RuntimeError("stop at scripting")
        with self.assertRaisesRegex(RuntimeError, "stop at scripting"):
            _editorial_plan(engine)
        engine.generate_script.assert_called_once_with({"topic":"different evergreen"})
        engine.generate_topic.assert_called_with(category="Engineering Marvels")
        engine.reset_mock()
        engine.research_topic.side_effect = WaitingForProvider("Emergency shutdown")
        with self.assertRaisesRegex(WaitingForProvider, "Emergency shutdown"):
            _editorial_plan(engine)
        engine.generate_topic.assert_called_once_with()

    def test_documentary_does_not_script_either_rejected_lead(self):
        from unittest.mock import Mock
        from generate_once import _editorial_plan
        from resilience import RejectedOutput
        engine = Mock()
        engine.generate_topic.side_effect = [{"topic": "initial"}, {"topic": "alternate"}]
        engine.research_topic.side_effect = RejectedOutput("Insufficient relevant evidence or invalid selection count")
        with self.assertRaises(RejectedOutput):
            _editorial_plan(engine)
        self.assertEqual(engine.research_topic.call_count, 2)
        engine.generate_script.assert_not_called()

    def test_pilot_restarts_without_advancing_and_passes_confirmed_handoff(self):
        from instagram_story_engine import InstagramStoryEngine, _check_directed_episode
        with tempfile.TemporaryDirectory() as tmp:
            engine = InstagramStoryEngine.__new__(InstagramStoryEngine)
            engine.state_file = Path(tmp) / "series.json"
            state = engine.ensure_active_series()
            self.assertEqual(len(state["parts"]), 8)
            ep = engine.expand_next_part(state)
            _check_directed_episode(json.dumps(ep), 1)
            self.assertEqual(sum(s["duration_seconds"] for s in ep["scenes"]), 57)
            restored = engine.load_state()
            self.assertEqual(engine.expand_next_part(restored), ep)
            self.assertNotIn("continuity_state", restored)
            engine.mark_part_complete(restored, ep, "reel.mp4", "confirmed")
            self.assertEqual(engine.load_state()["continuity_state"]["next_start"],
                             ep["continuity_state"]["next_start"])

    def test_production_font_draws_distinct_latin_and_tamil_glyphs(self):
        from video_engine import _find_font
        font = _find_font(40)
        def glyph(c):
            mask = font.getmask(c)
            return mask.size, bytes(mask)
        missing = glyph("\U0010ffff")
        for c in "PepperTRADE@!?0123நமக":
            self.assertNotEqual(glyph(c), missing, c)
        self.assertNotEqual(glyph("கி"), glyph("கு"))
        self.assertNotEqual(glyph("ABC"), glyph("XYZ"))

    def test_stock_search_prefers_episode_subject_over_unrelated_first_hit(self):
        from visual_engine import _rank_footage_hits
        hits = [{"tags": "woman, looking, people"}, {"tags": "market, city"},
                {"tags": "market, black pepper, spices"}]
        self.assertEqual(_rank_footage_hits("pepper market", hits), [hits[2], hits[1]])
        self.assertFalse(_rank_footage_hits("pepper sacks", hits[:2]))

    def test_series_cannot_checkpoint_duplicate_part_numbers(self):
        from instagram_story_engine import _check_outline
        part = {"part_number": 1, "title": "A bell", "summary": "A bell rings.", "hook": "Who?", "cliffhanger": "Why?"}
        outline = {"main_characters": ["The bell maker"], "parts": [part, dict(part, part_number=2)]}
        _check_outline(json.dumps(outline), 2)
        outline["parts"][1]["part_number"] = 1
        with self.assertRaisesRegex(ValueError, "out-of-order"):
            _check_outline(json.dumps(outline), 2)

    def test_quiet_mix_preserves_stereo_voice_and_music_tail_after_ducking_failure(self):
        import video_engine
        run = subprocess.run
        def fail_ducking(args, **kwargs):
            if any("sidechaincompress" in arg for arg in args):
                raise subprocess.CalledProcessError(1, args)
            return run(args, **kwargs)
        with tempfile.TemporaryDirectory() as directory, patch("video_engine.TEMP_DIR", Path(directory)), \
                patch("model_routing.STATE_DIR", Path(directory)), \
                patch.dict("os.environ", {"PIPELINE_FALLBACK_DAYS": "2", "AUTOMATION_STATE_GIT": ""}):
            voice = Path(directory) / "voice.wav"
            Sine(220).to_audio_segment(duration=1000).export(voice, format="wav").close()
            with patch("video_engine.subprocess.run", side_effect=fail_ducking):
                mix = video_engine.dialogue_mix(voice, 2, "cinematic", "quality")
            audio = AudioSegment.from_file(mix)
            self.assertEqual((audio.channels, audio.frame_rate), (2, 48000))
            self.assertGreater(audio[1400:1550].rms, 0)
            self.assertGreater(audio[250:500].dBFS - audio[1400:1550].dBFS, 18)

    def test_story_rejects_repeated_scene_or_wrong_episode(self):
        from instagram_story_engine import _check_episode
        scenes = [{"narration": f"இது கதை {i}", "visual_query": "ringing bell", "overlay_text": "Bell"}
                  for i in range(6)]
        episode = {"part_number": 2, "scenes": scenes, "part_title": "The bell", "caption": "Original fiction"}
        _check_episode(json.dumps(episode), 2)
        with self.assertRaisesRegex(ValueError, "number"):
            _check_episode(json.dumps(episode), 1)
        with self.assertRaisesRegex(ValueError, "title or caption"):
            _check_episode(json.dumps({**episode, "caption": " "}), 2)
        scenes[-1] = scenes[0]
        with self.assertRaisesRegex(ValueError, "repeats"):
            _check_episode(json.dumps(episode), 2)

    def test_trend_lead_cannot_relabel_itself_out_of_editorial_review(self):
        from gemini_engine import GeminiEngine
        engine = GeminiEngine.__new__(GeminiEngine)
        engine.client, engine.used_topics, engine.model_name, engine.fallback_models = None, [], "test", []
        with patch("gemini_engine.fresh_india_searches", return_value=["lead"]), \
                patch("gemini_engine.random.randrange", return_value=0), \
                patch("gemini_engine.get_trending_topics", return_value=[]), patch.object(engine, "_save_used_topics"), \
                patch("gemini_engine._generate_with_retry", return_value='{"topic":"test","category":"history"}'):
            self.assertEqual(engine.generate_topic()["category"], "Trending Topics")

    def test_footage_outage_promotes_backup_but_empty_search_does_not(self):
        from unittest.mock import Mock
        import visual_engine as visuals
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {
                "PIPELINE_FALLBACK_DAYS": "2", "AUTOMATION_STATE_GIT": ""}), \
                patch("model_routing.STATE_DIR", Path(directory)), \
                patch.object(visuals, "STOCK_VIDEO_DIR", Path(directory)), \
                patch.object(visuals, "PEXELS_API_KEY", "test"), patch.object(visuals, "PIXABAY_API_KEY", "test"):
            clip = Path(directory) / "source.mp4"
            clip.write_bytes(b"fixture")
            primary = Mock(side_effect=[None, visuals.FootageUnavailable()])
            with patch.object(visuals, "_fetch_pexels_video", primary), \
                    patch.object(visuals, "_fetch_pixabay_video", return_value=str(clip)):
                for i in range(3):
                    self.assertTrue(visuals.fetch_scene_videos([f"query {i}"])[0].is_file())
                    self.assertEqual((Path(directory) / "footage_route.json").exists(), i > 0)
            self.assertEqual(primary.call_count, 2)

    def test_caption_route_remembers_only_valid_translation(self):
        from unittest.mock import Mock
        client = Mock()
        client.models.generate_content.side_effect = [SimpleNamespace(text='[]'),
            SimpleNamespace(text='[{"id":0,"text":"A bell."}]'), SimpleNamespace(text='[{"id":0,"text":"A key."}]')]
        with tempfile.TemporaryDirectory() as directory, patch("model_routing.STATE_DIR", Path(directory)), \
                patch.dict("os.environ", {"PIPELINE_FALLBACK_DAYS": "1", "AUTOMATION_STATE_GIT": ""}):
            for sentence in ("Bell", "Key"):
                audios = [SentenceAudio(sentence, Path("unused"), 2, 0, "Hook")]
                translate_captions(audios, SimpleNamespace(client=client, model_name="primary", fallback_models=["backup"]))
            self.assertEqual([c.kwargs["model"] for c in client.models.generate_content.call_args_list],
                             ["primary", "backup", "backup"])

    def test_fallback_window_survives_restart_without_sliding_or_crossing_routes(self):
        from model_routing import RouteWindow
        models = ["primary", "companion", "cloud:backup"]
        with tempfile.TemporaryDirectory() as tmp, patch("model_routing.STATE_DIR", Path(tmp)), \
                patch.dict("os.environ", {"MODEL_FALLBACK_DAYS": "2", "AUTOMATION_STATE_GIT": ""}), \
                patch("model_routing.time.time", return_value=1000) as clock:
            RouteWindow("speech", models).success("companion")
            clock.return_value += 86400
            restarted = RouteWindow("speech", models)
            self.assertEqual(restarted.routes, ["companion", "primary", "cloud:backup"])
            restarted.success("companion")
            self.assertEqual(RouteWindow("text", models).routes, models)
            clock.return_value += 86400
            self.assertEqual(RouteWindow("speech", models).routes, models)

    def test_cloud_backup_after_two_throttles_then_reuse_on_fresh_runner(self):
        from unittest.mock import MagicMock
        audio = BytesIO()
        Sine(220).to_audio_segment(duration=1000).export(audio, format="wav")
        response = MagicMock(ok=True)
        response.json.return_value = {"audioContent": base64.b64encode(audio.getvalue()).decode()}
        error = RuntimeError("busy")
        error.status_code = 429
        with tempfile.TemporaryDirectory() as directory, patch("model_routing.STATE_DIR", Path(directory)), \
                patch.dict("os.environ", {"MODEL_FALLBACK_DAYS": "2", "AUTOMATION_STATE_GIT": "",
                    "GEMINI_TTS_FALLBACK_MODEL": "companion", "ENABLE_CLOUD_TTS_BACKUP": "true"}), \
                patch("natural_speech.GEMINI_API_KEY", "fixture"), patch("natural_speech.time.sleep"), \
                patch("natural_speech.genai.Client") as client, \
                patch("cloud_speech.google.auth.default", return_value=(object(), "fixture")), \
                patch("cloud_speech.AuthorizedSession") as session:
            root = Path(directory)
            gemini = client.return_value.interactions.create
            gemini.side_effect = error
            post = session.return_value.__enter__.return_value.post
            post.return_value = response
            first = GeminiNarrator("primary", "Charon", root / "cache")
            first.synthesize("First chapter", root / "one.wav", "Hook")
            self.assertEqual(first.model, "cloud:gemini-2.5-flash-tts")
            count = gemini.call_count
            second = GeminiNarrator("primary", "Charon", root / "cache")
            second.synthesize("First chapter", root / "again.wav", "Hook")
            self.assertEqual(post.call_count, 1)
            second.synthesize("Second chapter", root / "two.wav", "Introduction")
            self.assertEqual(gemini.call_count, count)
            self.assertEqual(post.call_count, 2)
            self.assertEqual(post.call_args.kwargs["json"]["voice"],
                             {"languageCode": "ta-IN", "modelName": "gemini-2.5-flash-tts", "name": "Charon"})

    def test_facts_reel_keeps_the_answer_or_skips_the_cut(self):
        from shorts_engine import _complete_opening
        def line(section, seconds):
            return SentenceAudio("Test", Path("unused"), seconds, 0, section)
        hook, answer = line("Hook", 18), line("Introduction", 24)
        result = _complete_opening([hook, answer, line("Background", 8)])
        self.assertEqual([item.section for item in result], ["Hook", "Introduction"])
        self.assertEqual(result[-1].gap_after_s, 0)
        self.assertEqual(answer.gap_after_s, .3)
        self.assertEqual(len(_complete_opening([hook, line("Introduction", 75)])), 2)
        self.assertFalse(_complete_opening([hook, line("Introduction", 165)]))
        self.assertFalse(_complete_opening([hook]))

    def test_camera_moves_preserve_frame_count_and_screen_direction(self):
        # A white marker near the left edge travels left on a push or rightward pan.
        def displacement(move):
            camera = _camera_filter({"direction": {"camera": move + ": detail"}}, 31, 10)
            raw = subprocess.check_output([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=320x48:r=10:d=3.1",
                "-vf", "drawbox=x=60:y=0:w=12:h=48:color=white:t=fill" + camera,
                "-pix_fmt", "gray", "-f", "rawvideo", "-"])
            self.assertEqual(len(raw), 31 * 320 * 48)
            def marker(row):
                return next(i for i, value in enumerate(row) if value > 128)
            return marker(raw[-320:]) - marker(raw[:320])

        self.assertEqual(displacement("locked"), 0)
        for move in ("push in", "pan right"):
            self.assertLess(displacement(move), -4)
        for move in ("pull back", "pan left"):
            self.assertGreater(displacement(move), 4)

    def test_streamed_render_keeps_clean_picture_across_shots_and_matching_audio(self):
        from video_engine import VideoEngine
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "footage.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=white:s=320x180:r=25",
                            "-t", "0.4", "-c:v", "libx264", str(source)], check=True)
            with (root / "check_combined.mp3").open("wb") as f:
                Sine(220).to_audio_segment(duration=2000).export(f, format="mp3")
            engine = VideoEngine()
            engine.w, engine.h, engine.fps = 320, 180, 25
            sa = SentenceAudio("test", root / "unused", 2, 0, "Hook",
                               "one two three four five six seven eight nine ten eleven twelve", 0,
                               shot_weights=((0, 1), (1, 1)))
            with patch("video_engine.TEMP_DIR", root), patch("video_engine.AUDIO_DIR", root), \
                    patch("video_engine.VIDEO_DIR", root), \
                    patch("video_engine.dialogue_mix", side_effect=lambda voice, *_: voice):
                out = engine.compose([sa], [], [], "check", "check", [source, source])
            streams = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                "-of", "json", str(out)]))["streams"]
            self.assertEqual([s["codec_name"] for s in streams], ["h264", "aac"])
            for stream in streams:
                self.assertAlmostEqual(float(stream["duration"]), 4, delta=.05)
            for t in ("0.5", "1.2", "1.8"):
                frame = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", t, "-i", str(out),
                    "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
                self.assertGreater(min(frame), 245)

    def test_incomplete_revision_is_withheld_before_render(self):
        from gemini_engine import GeminiEngine
        engine = GeminiEngine.__new__(GeminiEngine)
        engine.client, engine.model_name, engine.fallback_models = None, "test", []
        with patch("gemini_engine._generate_with_retry", return_value="[SECTION: Hook]\nHello!") as generate:
            with self.assertRaisesRegex(ValueError, "withheld after revision"):
                engine.generate_script({"topic": "Tamil science"})
            self.assertEqual(generate.call_count, 2)

    def test_publishing_receipt_prevents_duplicate_or_uncertain_uploads(self):
        from publish_prepared import _publish_once
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "video.mp4"
            video.write_bytes(b"rendered-artifact")
            receipt, path = {}, root / "receipt.json"
            upload = Mock(return_value="confirmed-id")
            self.assertEqual(_publish_once(path, receipt, "video", video, upload), "confirmed-id")
            loaded = json.loads(path.read_text())
            self.assertEqual(_publish_once(path, loaded, "video", video, upload), "confirmed-id")
            upload.assert_called_once()
            failed = Mock(return_value=None)
            with self.assertRaisesRegex(RuntimeError, "no ID"):
                _publish_once(path, loaded, "reel", video, failed)
            with self.assertRaisesRegex(RuntimeError, "uncertain"):
                _publish_once(path, loaded, "reel", video, failed)
            failed.assert_called_once()

    def test_hosted_instagram_upload_skips_binary_and_waits_for_processing(self):
        from instagram_uploader import InstagramUploader
        def response(data):
            return SimpleNamespace(status_code=200, text=json.dumps(data), json=lambda: data)
        with tempfile.TemporaryDirectory() as directory, \
                patch("instagram_uploader.requests.post") as post, \
                patch("instagram_uploader.requests.get") as get:
            video = Path(directory) / "reel.mp4"
            video.touch()
            post.side_effect = [response({"id": "container"}), response({"id": "published"})]
            get.return_value = response({"status_code": "FINISHED"})
            result = InstagramUploader("test-token", "test-user").upload_reel(
                str(video), "Fictional story", video_url="https://example.com/reel.mp4", thumb_offset=13500)
            self.assertEqual(result, "published")
            self.assertEqual(post.call_count, 2)
            created = post.call_args_list[0].kwargs["data"]
            self.assertIn("video_url", created)
            self.assertEqual(created["thumb_offset"], 13500)
            self.assertNotIn("upload_type", created)
            get.assert_called_once()

    def test_short_footage_loops_in_both_renderers(self):
        import numpy as np
        from moviepy.editor import VideoClip
        from video_engine import VideoEngine, _THEMES
        from shorts_engine import _vertical_bg

        def fixture():
            return VideoClip(lambda t: np.full((18, 32, 3), 100 + int(t * 100),
                                              dtype=np.uint8), duration=.25)

        audio = SentenceAudio("Test", Path("unused"), .8, 0, "Hook", "Test", 0)
        engine = VideoEngine()
        engine.w, engine.h = 32, 18
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.mp4"
            path.touch()
            with patch("video_engine.VideoFileClip", side_effect=lambda *a, **k: fixture()):
                clip = engine._video_sentence_clip(path, audio, _THEMES[0], .8, with_captions=False)
                self.assertEqual(clip.get_frame(.7).shape, (18, 32, 3))
                self.assertAlmostEqual(clip.duration, .8)
                clip.close()
            with patch("shorts_engine.VideoFileClip", side_effect=lambda *a, **k: fixture()), \
                    patch("shorts_engine.TEMP_DIR", Path(directory)):
                clip = _vertical_bg(path, None, audio, _THEMES[0], .8, 270, 480,
                                    with_captions=False)
                self.assertEqual(clip.get_frame(.7).shape, (480, 270, 3))
                self.assertAlmostEqual(clip.duration, .8)
                clip.close()

    def test_continuous_chapter_keeps_all_motion_shots_and_duration(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch("natural_speech.GeminiNarrator") as factory:
            factory.return_value.purpose = "facts"
            tone = Sine(220).to_audio_segment(duration=2000)
            factory.return_value.synthesize.side_effect = (
                lambda text, output, section: tone.export(output, format="wav")
            )
            engine = TTSEngine(output_dir=Path(directory), provider="gemini")
            audios = engine.generate_scene_audio([
                {"section": "Hook", "sentences": ["First visual shot."]},
                {"section": "Hook", "sentences": ["Second visual shot here."]},
                {"section": "Introduction", "sentences": ["A new chapter begins."]},
            ], "chapter")
            self.assertEqual(factory.return_value.synthesize.call_count, 2)
            self.assertEqual([idx for a in audios for idx, _ in a.visual_shots], [0, 1, 2])
            for audio in audios:
                self.assertAlmostEqual(sum(d for _, d in audio.visual_shots),
                                       audio.clip_duration_s)
            self.assertEqual(audios[0].sentence, "First visual shot. Second visual shot here.")

    def test_story_uses_one_connected_request_across_shot_labels(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch("natural_speech.GeminiNarrator") as factory:
            factory.return_value.purpose = "story"
            tone = Sine(220).to_audio_segment(duration=1000)
            factory.return_value.synthesize.side_effect = (
                lambda text, output, section: tone.export(output, format="wav")
            )
            engine = TTSEngine(output_dir=Path(directory), provider="gemini", purpose="story")
            audios = engine.generate_scene_audio([
                {"section": "A difficult choice", "sentences": ["She held the letter."]},
                {"section": "The surprise", "sentences": ["His name was inside."]},
            ], "story")
            self.assertEqual(len(audios), 1)
            self.assertEqual(factory.return_value.synthesize.call_count, 1)
            self.assertEqual(audios[0].section, "Story")
            self.assertEqual([idx for idx, _ in audios[0].visual_shots], [0, 1])

    def test_resume_draft_uses_saved_content_and_rejects_missing_shots(self):
        from generate_once import _load_draft
        with tempfile.TemporaryDirectory() as directory, \
                patch("visual_engine.require_motion_coverage") as coverage:
            root = Path(directory)
            image, video, draft_path = root / "image.jpg", root / "video.mp4", root / "draft.json"
            image.write_bytes(b"image")
            video.write_bytes(b"video")
            draft = {
                "run_id": "saved_draft", "topic": {"topic": "Saved topic"},
                "script": "Saved script.", "scenes": [{"sentences": ["Saved script."]}],
                "scene_images": [str(image)], "scene_videos": [str(video)],
            }
            draft_path.write_text(json.dumps(draft))
            loaded = _load_draft(draft_path)
            self.assertEqual(loaded[:3], ("saved_draft", draft["topic"], "Saved script."))
            coverage.assert_called_once_with([video], 1)
            draft["scene_videos"] = []
            draft_path.write_text(json.dumps(draft))
            with self.assertRaisesRegex(ValueError, "does not match"):
                _load_draft(draft_path)

    def test_pending_episode_is_reused_and_cleared_only_on_completion(self):
        from instagram_story_engine import InstagramStoryEngine
        engine = InstagramStoryEngine.__new__(InstagramStoryEngine)
        episode = {"series_id": "series", "part_number": 1, "part_title": "Part one"}
        state = {
            "series_id": "series", "next_part_index": 0,
            "parts": [{"part_number": 1}], "pending_episode": episode,
        }
        with patch.object(engine, "save_state") as save:
            self.assertIs(engine.expand_next_part(state), episode)
            self.assertEqual(state["next_part_index"], 0)
            save.assert_not_called()
            engine.mark_part_complete(state, episode, "reel.mp4", "published-id")
            self.assertEqual(state["next_part_index"], 1)
            self.assertNotIn("pending_episode", state)
            save.assert_called_once()

    def test_approved_profiles_follow_content_and_keep_story_casting(self):
        cases = [
            ("facts", "Tamil History", "", "explanatory_facts", "Charon"),
            ("facts", "Science Facts", "", "explanatory_facts", "Charon"),
            ("short", "Everyday science and technology", "", "explanatory_facts", "Charon"),
            ("facts", "Unknown & Surprising Facts", "Ancient surprises", "warm_facts", "Sulafat"),
            ("facts", "Psychology", "", "warm_facts", "Sulafat"),
            ("facts", "", "Ancient engineering", "explanatory_facts", "Charon"),
            ("facts", "", "Why a chair feels comfortable", "warm_facts", "Sulafat"),
            ("story", "Indian History", "A mother's sacrifice", "emotional_story", "Sulafat"),
            ("story", "Trending Topics", "An unexpected reunion", "emotional_story", "Sulafat"),
        ]
        for purpose, category, topic, name, voice in cases:
            with self.subTest(purpose=purpose, category=category, topic=topic):
                profile = select_narration_profile(purpose, category, topic)
                self.assertEqual((profile.name, profile.voice, profile.purpose),
                                 (name, voice, "facts" if purpose == "short" else purpose))

    def test_voice_override_preserves_story_delivery(self):
        profile = select_narration_profile("story", voice_override=" charon ")
        self.assertEqual((profile.voice, profile.purpose), ("Charon", "story"))
        self.assertEqual(select_narration_profile("facts", "World History",
                                                 voice_override=" AUTO ").voice, "Charon")
        with self.assertRaises(ValueError):
            select_narration_profile(voice_override="unrecognized")

    def test_one_narrator_spans_sections_and_explicit_audition_voice_wins(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch("natural_speech.GeminiNarrator") as factory, \
                patch.dict("os.environ", {"GEMINI_TTS_VOICE": "auto"}):
            tone = Sine(220).to_audio_segment(duration=500)
            factory.return_value.synthesize.side_effect = (
                lambda text, output, section: tone.export(output, format="wav")
            )
            engine = TTSEngine(output_dir=Path(directory), provider="gemini",
                               category="Engineering Marvels")
            audios = engine.generate_scene_audio([
                {"section": "Hook", "sentences": ["Have you wondered why?"]},
                {"section": "Deep Dive", "sentences": ["Here is the explanation."]},
            ], "casting")
            factory.assert_called_once()
            self.assertEqual(factory.call_args.kwargs["voice"], "Charon")
            self.assertEqual(len(audios), 2)
            self.assertEqual([call.args[2] for call in factory.return_value.synthesize.call_args_list],
                             ["Hook", "Deep Dive"])
            self.assertNotEqual(delivery_style("Hook", "facts"),
                                delivery_style("Deep Dive", "facts"))
            with patch.dict("os.environ", {"GEMINI_TTS_VOICE": "Charon"}):
                audition = TTSEngine(output_dir=Path(directory), provider="gemini",
                                      expressive_voice="Sulafat", category="Science Facts")
            self.assertEqual(audition.narration_profile.voice, "Sulafat")

    def test_expressive_audio_is_cached_and_instructions_are_metadata(self):
        buffer = BytesIO()
        Sine(220).to_audio_segment(duration=1000).export(buffer, format="wav")
        block = SimpleNamespace(data=base64.b64encode(buffer.getvalue()).decode())
        with tempfile.TemporaryDirectory() as directory, patch("natural_speech.GEMINI_API_KEY", "fixture"), \
                patch("natural_speech.genai.Client") as factory:
            factory.return_value.interactions.create.return_value = SimpleNamespace(output_audio=block)
            narrator = GeminiNarrator("test", "Sulafat", Path(directory) / "cache")
            narrator.synthesize("ஒரு second யோசிங்க.", Path(directory) / "first.wav", "Hook")
            narrator.synthesize("ஒரு second யோசிங்க.", Path(directory) / "second.wav", "Hook")
            self.assertEqual(factory.return_value.interactions.create.call_count, 1)
            kwargs = factory.return_value.interactions.create.call_args.kwargs
            self.assertEqual(kwargs["timeout"], 120.0)
            self.assertEqual(factory.call_args.kwargs["http_options"]["retry_options"]["attempts"], 1)
            part = kwargs["input"][0]["content"][0]
            self.assertEqual(part["text"], "ஒரு second யோசிங்க.")
            self.assertEqual(part["annotations"][0]["type"], "speech_metadata")
            self.assertEqual((Path(directory) / "first.wav").read_bytes(),
                             (Path(directory) / "second.wav").read_bytes())

    def test_expressive_quota_error_has_bounded_retries_and_no_downgrade(self):
        error = RuntimeError("quota")
        error.status_code = 429
        with tempfile.TemporaryDirectory() as directory, patch("natural_speech.GEMINI_API_KEY", "fixture"), \
                patch.dict("os.environ", {"GEMINI_TTS_FALLBACK_MODEL": ""}), \
                patch("natural_speech.genai.Client") as factory, \
                patch("natural_speech.time.sleep"):
            factory.return_value.interactions.create.side_effect = error
            narrator = GeminiNarrator("test", "Sulafat", Path(directory))
            with self.assertRaisesRegex(RuntimeError, "No automatic downgrade"):
                narrator.synthesize("Hello there", Path(directory) / "speech.wav", "Hook")
            self.assertEqual(factory.return_value.interactions.create.call_count, 1)

    def test_restarted_primary_reuses_companion_audio_after_throttle(self):
        error = RuntimeError("quota")
        error.status_code = 429
        buffer = BytesIO()
        Sine(220).to_audio_segment(duration=1000).export(buffer, format="wav")
        response = SimpleNamespace(output_audio=SimpleNamespace(data=base64.b64encode(buffer.getvalue()).decode()))
        with tempfile.TemporaryDirectory() as directory, patch("natural_speech.GEMINI_API_KEY", "fixture"), \
                patch.dict("os.environ", {"GEMINI_TTS_FALLBACK_MODEL": "companion"}), \
                patch("natural_speech.genai.Client") as factory, patch("natural_speech.time.sleep"):
            request = factory.return_value.interactions.create
            request.side_effect = [error, response]
            root = Path(directory)
            for name in ("first", "restart"):
                narrator = GeminiNarrator("primary", "Charon", root / "cache")
                narrator.synthesize("Hello there", root / (name + ".wav"), "Hook")
            self.assertEqual([c.kwargs["model"] for c in request.call_args_list],
                             ["primary", "companion"])
            self.assertEqual((root / "first.wav").read_bytes(), (root / "restart.wav").read_bytes())

    def test_connected_speech_preserves_dialogue(self):
        sentences = ["இது ஒரு test.", "Actually, it is interesting!", "நீங்க என்ன நினைக்கிறீங்க?"]
        grouped = TTSEngine._connected_utterances(sentences)
        self.assertEqual(grouped, [" ".join(sentences)])
        self.assertNotEqual(delivery_style("Hook", "facts"), delivery_style("Hook", "story"))

    def test_no_source_fails_before_generation(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch("visual_engine.STOCK_VIDEO_DIR", Path(directory)), \
                patch("visual_engine.PEXELS_API_KEY", ""), \
                patch("visual_engine.PIXABAY_API_KEY", ""):
            with self.assertRaisesRegex(ValueError, "No motion footage source"):
                require_motion_source()

    def test_narration_captions_and_picture_share_timeline(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "voice.wav"
            Sine(220).to_audio_segment(duration=800).export(path, format="wav")
            audios = [
                SentenceAudio("இது ஒரு test.", path, .8, 0, "Hook", "This is a test."),
                SentenceAudio("Next question?", path, .8, 1, "Hook", "What happens next?"),
                SentenceAudio("முடிவு.", path, .8, 2, "Conclusion", "Here is the answer."),
            ]
            output = TTSEngine(output_dir=root, provider="edge").combine_audio(audios, "test")
            picture_duration = sum(a.clip_duration_s for a in audios)
            self.assertAlmostEqual(len(AudioSegment.from_file(output)) / 1000,
                                   picture_duration, delta=.03)
            # A visual shot cut is not an extra scene pause.
            self.assertLess(audios[0].gap_after_s, .7)
            self.assertEqual(audios[-1].gap_after_s, 0)
            caption_duration = sum(d for a in audios for _, d in caption_pages(a))
            self.assertAlmostEqual(caption_duration, picture_duration, places=5)
            write_srt(audios, root / "test.srt", offset=5)
            self.assertIn("00:00:05,000", (root / "test.srt").read_text())

    def test_caption_translation_requires_order_and_english(self):
        engine = SimpleNamespace(client=None, model_name="test", fallback_models=[])
        audio = SentenceAudio("வணக்கம்!", Path("unused"), 1, 0, "Hook")
        for output in [
            [], [{"id": 1, "text": "Hello!"}], [{"id": 0, "text": "வணக்கம்"}]
        ]:
            with patch("caption_engine._generate_with_retry", return_value=json.dumps(output)):
                with self.assertRaises(ValueError):
                    translate_captions([audio], engine)
        with patch("caption_engine._generate_with_retry",
                   return_value='[{"id":0,"text":"Hello!"}]'):
            translate_captions([audio], engine)
        self.assertEqual(audio.subtitle, "Hello!")

    def test_verified_long_tamil_cue_fits_the_phone_without_changing_sidecars(self):
        text = "மணி சத்தம் கேட்டது. மீனா மின்சாரத்தை நிறுத்தியதும் அரங்கம் இருளில்"
        sa = SentenceAudio(text, Path("fixture.wav"), 4, 0, "Story", gap_after_s=0,
                           spoken_cues=[dict(text=text, en="The hall darkened.", start=.2, end=3.9)])
        original = caption_pages(sa)
        pages = _vertical_caption_pages(sa, 1080)
        self.assertGreater(len(pages), len(original))
        self.assertEqual(" ".join(t for t, _ in pages if t), text)
        self.assertAlmostEqual(sum(d for _, d in pages), 4)
        self.assertEqual((pages[0], pages[-1]), (original[0], original[-1]))
        self.assertEqual(caption_pages(sa), original)

    def test_caption_does_not_hold_one_word_for_half_a_sentence(self):
        text = "வண்டி முன்னாடி போகுது. சக்கரம் மட்டும் ஏன் பின்னாடி சுத்துற மாதிரி தெரியுது?"
        sa = SentenceAudio(text, Path("fixture.wav"), 4, 0, "Explanation", gap_after_s=0,
                           spoken_cues=[dict(text=text, en="Why?", start=0, end=4)])
        pages = _vertical_caption_pages(sa, 1080)
        self.assertEqual(pages[0][0], "வண்டி முன்னாடி போகுது.")
        self.assertLess(pages[0][1], pages[1][1])
        self.assertEqual(" ".join(line for line, _ in pages), text)

    def test_caption_pages_preserve_every_word(self):
        text = " ".join(f"word{i}" for i in range(31))
        audio = SentenceAudio("spoken", Path("unused"), 9, 0, "Hook", text, .5)
        pages = caption_pages(audio)
        self.assertEqual(" ".join(p for p, _ in pages), text)
        self.assertTrue(all(len(p.split()) <= 9 for p, _ in pages))
        self.assertAlmostEqual(sum(d for _, d in pages), 9.5)

    def test_caption_pages_hold_complete_thought(self):
        audio = SentenceAudio("spoken", Path("unused"), 5, 0, "Hook",
                              "Turn it over. Now read the handwriting.", 0)
        self.assertEqual([page for page, _ in caption_pages(audio, 6)],
                         ["Turn it over.", "Now read the handwriting."])

    def test_corrupt_caption_cache_is_repaired(self):
        engine = SimpleNamespace(client=None, model_name="fixture", fallback_models=[])
        audio = SentenceAudio("Hello", Path("unused"), 1, 0, "Hook")
        with tempfile.TemporaryDirectory() as directory, patch("caption_engine._generate_with_retry",
                return_value='[{"id":0,"text":"Hello!"}]') as translate:
            cache = Path(directory)
            translate_captions([audio], engine, cache)
            next(cache.glob("*.json")).write_text("[")
            translate_captions([audio], engine, cache)
            translate_captions([audio], engine, cache)
            self.assertEqual(translate.call_count, 2)
            self.assertEqual(audio.subtitle, "Hello!")

    def test_failed_tts_does_not_silently_delete_dialogue(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = TTSEngine(output_dir=Path(directory), provider="edge")
            with patch.object(engine, "_tts", side_effect=RuntimeError("unavailable")), \
                    patch("tts_engine.time.sleep"):
                with self.assertRaises(RuntimeError):
                    engine.generate_scene_audio([{"section": "Hook", "sentences": ["Hello friend."]}], "test")

    def test_voice_master_has_headroom(self):
        audio = _master_voice(Sine(220).to_audio_segment(duration=500).apply_gain(-20))
        self.assertLessEqual(audio.max_dBFS, -2.9)

    def test_missing_or_corrupt_video_blocks_motion_run(self):
        with self.assertRaises(ValueError):
            require_motion_coverage([None], 1)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.mp4"
            path.write_bytes(b"not video")
            with self.assertRaises(ValueError):
                require_motion_coverage([path], 1)

    def test_portrait_video_selection(self):
        def variant(w, h, link):
            return dict(width=w, height=h, link=link, file_type="video/mp4", quality="hd")
        result = _pick_best_video_file({"video_files": [
            variant(1920, 1080, "landscape"), variant(1080, 1920, "portrait")
        ]}, 1080, 1920)
        self.assertEqual(result, "portrait")


if __name__ == "__main__":
    unittest.main()
