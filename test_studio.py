"""No network, model downloads or live platform actions."""
import base64
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import wave
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import account_check
import audience_quality
import illustration
import research_memory
import trend_research
import campaign
import caption_engine
import cinematic
import automation_runner
import daily_cycle
import daily_delivery as delivery
import editorial_review
import content_strategy as strategy
import reference_research
import fact_short
import gemini_engine
import instagram_story_engine
import render_review
import seo_package
import studio
import studio_ai as ai
import studio_feedback
import studio_media
from tamil_delivery import scene_intent
import studio_score
import vertical_motion
import voice_check
from tts_engine import SentenceAudio, TTSEngine, set_audio_timeline
from seo_performance import creative_hint
from resilience import RejectedOutput, WaitingForProvider
from video_engine import score_cues


def direction(count):
    return dict(shots=[dict(scene=i, action=f"Demonstrate change {i}", aligned=True, visual_value=True,
                            animation=True, transition=True, language=True, fix="") for i in range(count)])


def investigation():
    return dict(prediction_scene=1, first_result=2, next_problem=3, proof=4, linked=True,
                prediction="The floor must lift the boat", observation="Only the waterline rises",
                application="Stored water can flow back once the chamber level falls below it",
                reason="Raising the boat consumes water; side basins store some for the next lift.")


class StudioTests(unittest.TestCase):
    @staticmethod
    def wheel_shot():
        part = dict(shape="wheel", finish="metal", color="#8899aa", size=[2, 2, .5],
                    start=[0, 1, 0, 0, 0, 0], end=[0, 1, 0, 0, 0, 90])
        return {"set": "workshop", "light": "dawn", "parts": [part, dict(part, shape="flange")],
                "from": [0, 2, 4], "to": [5, 2, 4], "target": [0, 1, 0], "beam": [0, 0]}

    def test_explainer_restore_rejects_cartoon_cast_and_replacement_footage(self):
        shot = self.wheel_shot()
        production = dict(FINAL_APPROVED_SCENE_PLAN=[{"narration": "சக்கரம் சுத்துது."}],
                          cinematic_shots=[shot], footage=[dict(source="cinematic.js:workshop:" + "a"*64)])
        cinematic.verify_explainer(production)
        shot["parts"][0]["shape"] = "man"
        with self.assertRaises(RejectedOutput):
            cinematic.verify_explainer(production)
        shot["parts"][0]["shape"] = "wheel"
        production["footage"][0]["source"] = "stock"
        with self.assertRaises(RejectedOutput):
            cinematic.verify_explainer(production)

    def test_reel_discovery_uses_educational_pitches_and_skips_used_subjects(self):
        journal = dict(cycle={"cycle_id": "reel"}, content_history={"last": {"subject": "cool roof"}})
        idea = dict(category="Construction", subject="cool roof", entities="roof", concept="Reflecting heat",
                    prediction="Thickest tile stays coolest", deciding_clue="Same thickness, different reflection",
                    first_result="Less heat enters", next_problem="Winter heating demand",
                    hook="கூரை சூடாகலையா?", structure="comparison", ending="reflection",
                    visual="sunlight bounces off the tile", stakes="comfort")
        fresh = dict(idea, category="Agriculture", subject="microirrigation", entities="emitter",
                     prediction="All emitters drip equally", deciding_clue="Last cup fills more slowly",
                     first_result="water reaches first plant", next_problem="unequal pressure at last plant",
                     concept="Watering only the roots", hook="வேர் வரை போகுமா?", ending="wet soil")
        engine = Mock()
        engine.reference_first_short.return_value = {"topic": "How does an emitter work?"}
        with patch("trend_research.tamil_leads", return_value=[]), \
                patch("studio_ai.generate", return_value=json.dumps([idea, fresh, dict(idea, category="Comedy")])), \
                patch("fact_short.fetch_pages", return_value=[dict(official=True), {}]):
            result = fact_short.reel_research(engine, daily_cycle.scheduled_time("2027-01-01").date(), journal)
        engine.reference_first_short.assert_called_once_with("Agriculture", subject_hint="microirrigation", pitch=fresh)
        self.assertEqual(result["creative_direction"], fresh)

    def test_opening_needs_progress_not_a_second_teaser(self):
        hook = "வேர்க்கடலைதானே இது?"
        for second in ("வேர்க்கடலைதானே   இது!", "இதைக் கவனிங்க.", "இப்ப பாருங்க!"):
            with self.subTest(second=second):
                self.assertTrue(audience_quality.explainer_fixes([{"narration": hook}, {"narration": second}]))
                self.assertTrue(audience_quality.explainer_fixes([{"narration": hook+" "+second}]))
        self.assertFalse(audience_quality.explainer_fixes([{"narration": hook}]))
        self.assertFalse(audience_quality.explainer_fixes([
            {"narration": hook}, {"narration": "அப்ப இந்தக் காம்பு ஏன் மேல போகுது?"}]))

    def test_empty_opening_and_sub_ninety_script_fail_before_director(self):
        for line, score in [("காரைப் பாருங்க.", 10), ("பின்னாடி சுத்துதா?", 8.9),
                            ("கடைசி வரை பாருங்க!", 10), ("கமெண்ட்ல சொல்லுங்க.", 10)]:
            card = dict(scores=dict.fromkeys(studio.CRITERIA, score), fixes=[], warnings=[], unsupported_claims=[])
            with patch.dict(os.environ, STUDIO_VERTICAL_REVISIONS="0"), \
                    patch("editorial_review.request", return_value=json.dumps(card)) as ask, \
                    self.assertRaises(audience_quality.CandidateRejected):
                editorial_review.approve(None, "engineering Reel", {"scenes": [{"narration": line}]},
                                         {"evidence": ["fixture"]}, self.fail, factual=True, vertical=True)
            ask.assert_called_once()

    def test_channel_narrator_is_a_policy_slot_not_an_arbitrary_speaker(self):
        policy = ai.policy()
        self.assertEqual(ai.explainer_voice(), "Charon")
        with patch.dict(os.environ, STUDIO_POLICY=json.dumps(dict(policy, explainer_voice="Sulafat"))):
            self.assertEqual(ai.explainer_voice(), "Sulafat")
        with patch.dict(os.environ, STUDIO_POLICY=json.dumps(dict(policy, explainer_voice="unknown"))):
            with self.assertRaisesRegex(ValueError, "narrator slot"):
                ai.policy()

    def test_studio_reel_is_sourced_and_never_advances_fiction(self):
        delivery.BUNDLE.mkdir(exist_ok=True)
        scene = {"evidence_ids": [0]}
        sheet = dict(part_title="Jack", caption="Hydraulics", hashtags=["#Engineering"],
                     profile=fact_short.REEL, evidence=["pressure"], scenes=[scene],
                     FINAL_APPROVED_SCENE_PLAN=[scene])
        with patch.object(fact_short, "studio_vertical", return_value=("clip", sheet)), \
                patch.object(delivery, "pack", side_effect=lambda *args, **kw: kw), \
                patch.object(delivery, "story", side_effect=AssertionError), \
                patch.object(fact_short, "validate_sheet") as validate, patch.object(studio, "verify_facts") as facts:
            item = studio.make_vertical("2027-01-01", "vertical", {})
            self.assertEqual(item["content_type"], "explainer Reel")
            studio.verify_vertical(sheet, "vertical", "2027-01-01", item)
            validate.assert_called_once()
            facts.assert_called_once_with([scene], ["pressure"], [[0]])
            with self.assertRaises(RejectedOutput):
                studio.verify_vertical(sheet, "vertical", "2027-01-01", dict(item, series_id="old"))

    def test_orbital_cast_rejects_suit_swaps_across_shots(self):
        scene = {"visual_prompt": "Two astronauts, Nila and Kathir, signal in Earth orbit."}
        shot = {"set": "eva", "light": "night", "from": [0, .3, 6], "to": [8, .2, 4],
                "target": [0, -.5, 0], "beam": [0, 0], "parts": [],
                "eva": {"red": "Nila", "blue": "Kathir", "action": "blue_signal"}}
        swapped = dict(shot, eva=dict(shot["eva"], red="Kathir", blue="Nila"))
        with self.assertRaises(RejectedOutput):
            cinematic.validate(shot, "Nila and Kathir in a fishing boat")
        with patch("cinematic.find_spec", return_value=True), \
                patch("cinematic.campaign.stage", side_effect=lambda name, data, make: make()), \
                patch("cinematic.studio_ai.generate", side_effect=map(json.dumps, [shot, swapped, swapped])):
            with self.assertRaisesRegex(RejectedOutput, "after revision"):
                cinematic.plan([scene, scene], portrait=True)

    def test_3d_director_cannot_substitute_lighthouse_or_camera_only_motion(self):
        shot = {"set": "beacon", "from": [0, 2, 31], "to": [5, 4, 26], "target": [0, 7, 0],
                "parts": [], "beam": [-72, 30], "light": "night"}
        cinematic.validate(shot, "கலங்கரை விளக்கம்")
        with self.assertRaises(RejectedOutput):
            cinematic.validate(shot, "a working mill")
        actor = dict(shape="woman", color="#917852", finish="matte", size=[1, 1, 1],
                     start=[0]*6, end=[0]*6)
        shot.update(set="workshop", parts=[actor, dict(actor, shape="box")])
        with self.assertRaises(RejectedOutput):
            cinematic.validate(shot, "turn the handle")
        actor["hand"] = [.25, .9, .1, .3, 1.3, .4]
        actor.update(reaction="concerned", gaze=[15, 20])
        cinematic.validate(shot, "turn the handle")
        shot["parts"][1]["reaction"] = "amused"
        with self.assertRaises(RejectedOutput):
            cinematic.validate(shot, "turn the handle")
        del shot["parts"][1]["reaction"]
        actor["hand"][5] = 5
        with self.assertRaises(RejectedOutput):
            cinematic.validate(shot, "turn the handle")

    def test_actor_motion_uses_dry_speech_and_stops_during_silence(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "voice.wav"
            with wave.open(str(path), "wb") as wav:
                wav.setparams((1, 2, 24000, 0, "NONE", ""))
                wav.writeframes(b"\x00\x00"*8000 + b"\x00\x20"*8000 + b"\x00\x00"*8000)
            levels = cinematic.speech_envelope(path)
        self.assertEqual(len(levels), 30)
        self.assertEqual(max(levels[:10] + levels[20:]), 0)
        self.assertGreater(min(levels[10:20]), .8)

    def test_one_visible_speaker_at_a_time(self):
        actor = dict(shape="woman", color="#917852", finish="matte", size=[1, 1, 1],
                     start=[0]*6, end=[1, 0, 0, 0, 0, 0], speaking=True)
        shot = {"set": "workshop", "from": [0, 2, 5], "to": [5, 2, 5], "target": [0, 1, 0],
                "parts": [actor, dict(actor, shape="man")], "beam": [0, 0], "light": "night"}
        with self.assertRaises(RejectedOutput):
            cinematic.validate(shot, "A listener turns to the speaker")
        actor["speaking"] = False
        cinematic.validate(shot, "A listener turns to the speaker")

    def test_quick_answer_and_hesitant_answer_have_different_timing(self):
        def pause(mood, reply):
            first = SentenceAudio("எங்க இருக்க?", Path("a.wav"), 1, 0, "Story",
                                  natural_delivery=True, delivery_mood="invite")
            answer = SentenceAudio("இங்கதான்.", Path("b.wav"), 1, 1, "Story",
                                   natural_delivery=True, delivery_mood=mood, reply=reply)
            set_audio_timeline([first, answer])
            return first.gap_after_s
        self.assertLess(pause("connect", True), pause("connect", False))
        self.assertLess(pause("connect", True), pause("tender", True))

    def test_subtext_changes_delivery_without_changing_dialogue(self):
        line = "இங்கேயா?"
        for note, expected in [("quiet grief", "tender"), ("fear", "suspense"),
                               ("teasing", "wry"), ("unrecognized", "invite")]:
            self.assertEqual(scene_intent({"emotion": note}, line), expected)

    def test_category_experiment_requires_watch_and_like_rates_not_raw_likes(self):
        rows = [dict(platform="YouTube", content_type="Short", media_id=str(i), window_days=7,
                     category="Space" if i < 4 else "Farm", duration=45,
                     metrics=dict(views=1000, likes=50 if i < 4 else 20, shares=6,
                                  avg_percentage_viewed=72)) for i in range(8)]
        def picks():
            return strategy.audience_preferences(rows, "YouTube", "Short")
        self.assertEqual(list(picks()), ["Space"])
        rows[-1]["content_type"] = "documentary"
        self.assertFalse(picks())
        rows[-1]["content_type"] = "Short"
        for row in rows[:4]:
            row["metrics"]["avg_percentage_viewed"] = 21
        self.assertFalse(picks())
        for row in rows[:4]:
            row["metrics"].update(avg_percentage_viewed=72, views=2500)
        self.assertFalse(picks())

    def test_originality_checks_middle_of_reworded_script(self):
        clause = ("வெளியே நின்ற ஒருவருக்கு அந்த இரண்டு கதவுகளும் ஒரே மாதிரி தெரியும் "
                  "ஆனால் உள்ளே இருக்கும் சிறிய கண்ணாடி ஒளி வரும் திசையை மட்டும் மாற்றும்")
        with self.assertRaises(RejectedOutput):
            strategy.check_passages("புது கேள்வி! "+clause+" வேறு முடிவு.", [
                dict(script="பழைய தொடக்கம் "+clause.replace("ஆனால்", "ஆனால்,")+" பழைய முடிவு")])
        strategy.check_passages("அந்த இரண்டு கதவுகளும் ஒரே மாதிரி தெரியும்", [dict(script=clause)])

    def test_score_is_sample_aligned_with_real_silence_and_distinct_arrangements(self):
        tracks = set()
        with tempfile.TemporaryDirectory() as root:
            for dest in ("shorts", "instagram", "youtube"):
                path = Path(root)/"music.wav"
                studio_score.write_score(path, 5, [(1.35,"heritage"),(.45,"silence"),(2.2,"playful")],
                                         [(1.46,880)], dest)
                with wave.open(str(path)) as stream:
                    self.assertEqual((stream.getnframes(),stream.getframerate(),stream.getnchannels()),
                                     (240000,48000,2))
                    tracks.add(stream.readframes(64800))
                    self.assertEqual(stream.readframes(21600),bytes(21600*4))
                    self.assertTrue(any(stream.readframes(105600)))
                    self.assertEqual(stream.readframes(48000),bytes(48000*4))
        self.assertEqual(len(tracks),3)

    def test_night_cast_speaks_only_on_its_turn_and_cannot_change_identity(self):
        motion = dict(set="moon_lane", move="push", layers=[
            dict(name="Kumar", art="ink_driver", poses=[[140,310,1,0],[110,330,1,12]]),
            dict(name="Thara", art="ink_passenger", poses=[[380,310,1,0],[350,280,1,0]])])
        scene = dict(narration="யாரு?", characters=["Kumar","Thara"], speaker="Kumar", motion=motion)
        plan = vertical_motion.directed_plan([scene])
        self.assertEqual([layer["speaking"] for layer in plan[0][0][0]["layers"]], [True,False])
        changed = dict(motion, layers=[motion["layers"][0],dict(motion["layers"][1], name="Rani")])
        with self.assertRaisesRegex(RejectedOutput, "cast identity"):
            vertical_motion.directed_plan([scene,dict(scene, motion=changed, characters=["Kumar","Rani"])])

    def test_short_discovery_does_not_override_stronger_visual_pitch_with_agriculture(self):
        farm = dict(subject="rice harvest", category="Agriculture", entities="paddy",
                    prediction="Blade frees grain", deciding_clue="Grain still attached",
                    first_result="cut plants", next_problem="separate grain",
                    hook="நெல் அறுவடை", concept="Harvesting rice", structure="field tour",
                    visual="rice field", ending="harvest", stakes="food")
        lock = dict(subject="canal lock", category="Engineering", entities="boat gates",
                    prediction="Floor rises", deciding_clue="Stripe stays fixed on wall",
                    first_result="boat enters chamber", next_problem="water levels differ",
                    hook="படகு படியேறுமா?", concept="Why shut both gates to move forward?",
                    structure="compare two water levels", visual="boat below a stationary painted stripe",
                    ending="water carries the boat above the stripe", stakes="passage")
        with patch("trend_research.tamil_leads", return_value=[]), \
                patch("studio_ai.generate", return_value=json.dumps([farm, lock, farm])):
            ideas = strategy.discover("short", {"cycle": {"cycle_id": "puzzle"}})
        self.assertEqual([i["subject"] for i in ideas], ["canal lock", "rice harvest"])

    def test_stronger_demonstration_wins_even_if_same_subject_was_pitched_first(self):
        tour = dict(subject="canal lock", category="Engineering", entities="boat gates",
                    prediction="Floor rises", deciding_clue="Fixed stripe",
                    first_result="shut the gates", next_problem="boat still below exit",
                    hook="படகு படியேறுமா?", concept="Why shut both gates to move forward?",
                    structure="tour the entire site", visual="an impressive wide view of the canal at sunset",
                    ending="the vessel reaches a higher channel", stakes="passage")
        test = dict(tour, structure="track boat against painted stripe as chamber fills",
                    visual="boat below stripe", ending="rising water lifts boat past stripe")
        for batch in ([tour, test], [test, tour]):
            self.assertEqual(strategy.rank(batch, [], [], educational=True), [test])
        with self.assertRaises(RejectedOutput):
            strategy.rank([dict(test, ending=test["concept"]), dict(test, hook="கடைசி வரை பாருங்க")],
                          [], [], educational=True)
        with self.assertRaises(RejectedOutput):
            strategy.rank([dict(test, next_problem=test["first_result"])], [], [], educational=True)

    def test_prediction_must_differ_from_clue_and_reward_an_observable_detail(self):
        plant = dict(subject="peanut", category="Agriculture", entities="flower peg",
                     hook="வேர்ல காய்க்குமா?", concept="Where does the pod form?",
                     visual="peg beside a root", prediction="Pod grows on the root",
                     deciding_clue="Trace peg back to flower", structure="follow the same shoot",
                     first_result="The peg carries the developing ovary down",
                     next_problem="hard surface blocks entry", ending="loose soil allows entry",
                     stakes="pod development")
        vague = dict(plant, deciding_clue="Watch the ground")
        repeated = dict(plant, prediction=plant["deciding_clue"]+"?")
        for batch in ([vague, repeated, plant], [plant, repeated, vague]):
            self.assertEqual(strategy.rank(batch, [], [], educational=True), [plant])
        with self.assertRaises(RejectedOutput):
            strategy.rank([repeated], [], [], educational=True)

    def test_machine_pitch_prefers_tracking_the_unfinished_output(self):
        build = dict(subject="paddy cleaning", category="Agriculture", hook="கல் ஏன் மிச்சம்?",
                     concept="Remove a stone without picking by hand", entities="stone sieve grain",
                     visual="stone beside grain", structure="follow stone through sieve to deck",
                     prediction="sieve catches all debris", deciding_clue="same size",
                     first_result="straw caught but stone passes", next_problem="stone matches grain size",
                     ending="deck carries stone uphill away from grain", stakes="clean grain")
        tour = dict(build, first_result="straw caught but matching size passes", next_problem="stone matches size")
        for ideas in ([tour, build], [build, tour]):
            self.assertEqual(strategy.rank(ideas, [], [], educational=True), [build])

    def test_visible_recovery_beats_an_equally_novel_parts_tour(self):
        repair = dict(subject="Key Bridge salvage", category="Engineering", entities="channel sonar",
                      prediction="Visible water is clear", deciding_clue="Submerged obstruction",
                      hook="கப்பல் போகுமா?", concept="How to clear unseen debris?",
                      visual="wreck blocks channel", structure="map submerged debris",
                      first_result="sonar locates debris", next_problem="debris hidden from sonar",
                      stakes="ships need channel access", ending="divers verify debris; ships use channel")
        tour = dict(repair, stakes="interesting engineering")
        for batch in ([tour, repair], [repair, tour]):
            self.assertEqual(strategy.rank(batch, [], [], educational=True), [repair])

    def test_perfect_scores_cannot_rescue_a_disconnected_second_half(self):
        urls = ["https://example.org/locks", "https://example.net/basins"]
        context = dict(sources=urls, evidence=[dict(note="A lock raises a boat.", sources=urls)])
        scenes = [dict(narration=line, evidence_ids=[0]) for line in (
            "படகு படியேறுமா?", "தண்ணி மேல வருது.", "படகு மேல வருது.", "திரும்பி வந்தா?", "படகு கீழே போகுது.")]
        card = dict(scores=dict.fromkeys(studio.CRITERIA, 10), warnings=[], unsupported_claims=[], fixes=[])
        claim = dict(checks=[dict(scene=0, status="supported", sources=[0], issues=[])])
        arc = dict(investigation(), linked=False, reason="Repeating the lift in reverse adds no insight.")
        reviews = [card, *([claim]*5), dict(direction(5), arc=arc)]
        with patch.dict(os.environ, STUDIO_VERTICAL_REVISIONS="0"), \
                patch("editorial_review.request", side_effect=map(json.dumps, reviews)), \
                patch("studio_ai.moderate") as moderate, \
                self.assertRaisesRegex(audience_quality.CandidateRejected, "curiosity"):
            editorial_review.approve(None, "engineering Reel", dict(scenes=scenes), context,
                                     self.fail, factual=True, vertical=True)
        moderate.assert_not_called()

    def test_discovery_needs_two_distinct_cited_answers_before_release(self):
        refs = [[], [], [0], [], [1]]
        scenes = [{} for _ in refs]
        arc = investigation()
        self.assertEqual(audience_quality.arc_fixes(arc, scenes, refs), [])
        for bad in (None, dict(arc, first_result=True), dict(arc, next_problem=2),
                    dict(arc, prediction_scene=2), dict(arc, observation=arc["prediction"].upper()+"!"),
                    dict(arc, application=" "), dict(arc, prediction=None),
                    dict(arc, proof=5), dict(arc, reason=" ")):
            self.assertTrue(audience_quality.arc_fixes(bad, scenes, refs))
        self.assertTrue(audience_quality.arc_fixes(arc, scenes, refs[:-1]+[[]]))
        self.assertTrue(audience_quality.arc_fixes(dict(arc, first_result=4, next_problem=5, proof=6),
                                                    [{}]*7, [[0]]*7))

    def test_series_genre_rotation_preserves_active_comedy_and_factual_routing(self):
        journal = dict(content_history={"last": dict(role="vertical", category="Horror")})
        pitches = [dict(subject=subject, category=category, concept=subject, entities=subject,
                        hook=hook, structure=subject, ending=subject, visual=subject, stakes=subject)
                   for subject, category, hook in [("empty swing", "Horror", "யார் வந்தது?"),
                                                   ("wrong parcel", "comedy", "இது யாருக்கு?"),
                                                   ("rice harvest", "Agriculture", "எப்படி அறுப்பது?")]]
        pitches[-1].update(prediction="Blade frees grain", deciding_clue="Grain still attached",
                           first_result="cut plants", next_problem="separate grain",
                           ending="threshing separates grain from stalks")
        with patch("trend_research.tamil_leads", return_value=[]), \
                patch("studio_ai.generate", return_value=json.dumps(pitches)):
            for role, expected in [("vertical", "Comedy"), ("short", "Agriculture")]:
                journal["cycle"] = dict(cycle_id=role)
                choices = strategy.discover(role, journal)
                self.assertEqual(choices[0]["category"], expected)
                self.assertEqual(len(choices), 2 if role == "vertical" else 1)
            journal["cycle"] = dict(cycle_id="next")
            active = dict(series_bible={}, parts=[{}], next_part_index=0, theme="Comedy")
            picks = strategy.discover("vertical", journal, active)
            self.assertEqual([p["subject"] for p in picks], ["wrong parcel"])
            self.assertEqual({p["category"] for p in picks}, {"Comedy"})
        prompt = editorial_review.review_prompt("serialized fiction", {}, {"direction": picks[0]})
        self.assertIn("comic timing", prompt)
        self.assertNotIn("psychological pressure", prompt)

    def test_courtyard_props_compile_and_lamp_flicker_cannot_replace_action(self):
        def shot(prop, end):
            return dict(narration="அது என்ன?", motion=dict(set="courtyard_dusk", move="locked", layers=[
                dict(name="pot", art="cut_pot", poses=[[235,390,.8,0]]*2),
                dict(name="subject", art=prop, poses=[[200,220,.7,0],[230,end,.7,0]])]))
        for prop in ("tomato", "paddy", "oil_lamp", "clay_pot"):
            vertical_motion.directed_plan([shot(prop, 395)])
        still = shot("oil_lamp", 220)
        still["motion"]["layers"][1]["poses"][1][0] = 200
        with self.assertRaisesRegex(RejectedOutput, "camera movement"):
            vertical_motion.directed_plan([still])

    def test_weighted_thresholds_keep_existing_vetoes_and_never_round_up(self):
        for number, band in [(9, "excellent"), (8.5, "very_good"), (8.49999, "revise"),
                             (8, "revise"), (7.99999, "reject")]:
            result = audience_quality.score(dict.fromkeys(studio.CRITERIA, number))
            self.assertEqual(result["band"], band)
            self.assertAlmostEqual(result["total_score"], number*10)
        scores = dict.fromkeys(studio.CRITERIA, 10)
        scores.update(originality=7.9, pacing=8.4)
        result = audience_quality.score(scores)
        self.assertGreater(result["total_score"], 90)
        self.assertEqual(result["points"]["originality"], 11.85)
        self.assertEqual(set(result["failed_criteria"]), {"originality", "pacing"})

    def test_low_total_rejects_without_spending_revision_or_director_call(self):
        verdict = dict(scores=dict.fromkeys(studio.CRITERIA, 7), fixes=["Change premise"],
                       warnings=[], unsupported_claims=[])
        with patch("editorial_review.request", return_value=json.dumps(verdict)) as ask, \
                patch("studio_ai.moderate") as moderation, self.assertRaises(audience_quality.CandidateRejected):
            editorial_review.approve(None, "serialized fiction", {"scenes":[{"narration":"old"}]}, {},
                                     self.fail, factual=False, vertical=True)
        ask.assert_called_once()
        moderation.assert_not_called()
        saved = json.loads(next(self.root.glob("*.quality.json")).read_text())
        self.assertEqual((saved["total_score"], saved["final_approval"]), (70, "rejected"))

    def test_director_can_veto_perfect_script_and_must_review_new_version(self):
        card = dict(scores=dict.fromkeys(studio.CRITERIA, 10), fixes=[], warnings=[], unsupported_claims=[])
        veto = direction(2)
        veto["shots"][1].update(aligned=False, fix="Show key turning in lock, not an empty corridor")
        original = dict(scenes=self.comedy()["scenes"][:2])
        replacement = dict(original["scenes"][1]["motion"], move="tilt")
        with patch("editorial_review.request", side_effect=map(json.dumps, [card,veto,replacement,card,direction(2)])) as ask, \
                patch("studio_ai.moderate", return_value="ok"):
            draft, receipt = editorial_review.approve(None, "serialized fiction", original, {}, self.fail,
                                                      factual=False, vertical=True)
        self.assertIn("key turning", ask.call_args_list[2].args[1])
        self.assertEqual(ask.call_count, 5)
        self.assertEqual(draft["scenes"][0], original["scenes"][0])
        self.assertEqual(draft["scenes"][1]["motion"], replacement)
        report = audience_quality.require_report(receipt, draft["scenes"], False)
        self.assertEqual(report["revision_history"][0]["failed_criteria"], ["scene_alignment"])
        self.assertEqual(report["final_approval"], "pending_media")
        with self.assertRaises(RejectedOutput):
            audience_quality.require_report(receipt, original["scenes"], False)
        for bad in [[], direction(1)["shots"], [direction(1)["shots"][0]]*2]:
            with self.assertRaises(RejectedOutput):
                audience_quality.inspect_shots(bad, 2)
        repeated = direction(2)["shots"]
        repeated[1]["action"] = repeated[0]["action"]
        with self.assertRaisesRegex(RejectedOutput, "Repeated scene observation"):
            audience_quality.inspect_shots(repeated, 2)

    def test_unlinked_fact_cannot_borrow_adjacent_shot_sources(self):
        raw = json.dumps(dict(checks=[dict(scene=0, status="supported", sources=[0], issues=[])]))
        scene = dict(narration="Water flows.", evidence_ids=[])
        self.assertTrue(editorial_review.claim_issues(raw, [scene], ["Water flows."]))

    def test_rejected_short_changes_topic_but_not_on_transport_hold(self):
        ideas = [dict(subject=name, category="Science") for name in ("Moon", "Gecko", "Compass")]
        urls = ["https://a.org", "https://b.org"]
        with patch("content_strategy.discover", return_value=ideas), \
                patch("fact_short.short_pages", return_value=[dict(url=urls[0], official=True), dict(url=urls[1])]), \
                patch.object(gemini_engine.GeminiEngine, "reference_first_short",
                    side_effect=lambda category, subject_hint, pitch: dict(topic=subject_hint, sources=urls)), \
                patch("fact_short._produce_topic", side_effect=[audience_quality.CandidateRejected("weak"),
                    WaitingForProvider("quota")]) as make, self.assertRaises(WaitingForProvider):
            fact_short.produce("2027-01-01", journal={"cycle":{"cycle_id":"sample"}})
        self.assertEqual([c.args[1]["topic"] for c in make.call_args_list], ["Moon","Gecko"])

    def test_episode_veto_restages_same_part_without_saving_rejected_draft(self):
        engine = Mock()
        state = dict(series_id="ongoing", parts=[{},{}], next_part_index=1, published=["first"],
                     continuity_state={"pending":["letter"]}, casting={"voice":"Sulafat"})
        engine.load_state.return_value = state
        engine.ensure_active_series.return_value = state
        episode = dict(part_number=2, series_title="Letter", continuity_state={"resolved":["letter"]},
                       casting=state["casting"])
        engine.expand_next_part.side_effect = [episode, dict(episode, part_title="alternate")]
        ideas = [dict(subject="first blocking"), dict(subject="second blocking")]
        with patch("automation_runner.InstagramStoryEngine", return_value=engine), \
                patch("content_strategy.discover", return_value=ideas), \
                patch("automation_runner.review_vertical", side_effect=[
                    audience_quality.CandidateRejected("weak"), audience_quality.CandidateRejected("still weak")]), \
                patch("automation_runner.render_instagram_reel") as render:
            result = automation_runner.run_instagram_pipeline(skip_upload=True,
                studio_journal={"cycle":{"cycle_id":"held"}})
        self.assertTrue(result["rejected"])
        self.assertEqual(engine.direction, ideas[1])
        self.assertEqual(engine.expand_next_part.call_args.args[0]["next_part_index"], 1)
        engine.generate_series_outline.assert_not_called()
        engine.save_state.assert_not_called()
        render.assert_not_called()

    def test_documentary_replacement_is_bounded_and_reuses_writing_checkpoints(self):
        from generate_once import _editorial_plan

        engine = Mock()
        engine.generate_topic.side_effect = [dict(topic="tides"), dict(topic="lenses")]
        engine.research_topic.side_effect = lambda lead: lead
        engine.generate_script.return_value = "[SECTION: Hook] Hello ELIZA."
        engine.generate_scene_queries.return_value = ["terminal"]
        engine.generate_metadata.return_value = {}
        with patch("editorial_review.approve", side_effect=audience_quality.CandidateRejected("low score")):
            for _ in range(2):
                with self.assertRaises(audience_quality.CandidateRejected):
                    _editorial_plan(engine)
        self.assertEqual(engine.generate_topic.call_count, 2)
        self.assertEqual(engine.generate_script.call_count, 2)

    def test_maya_requires_exact_voice_pair_and_cannot_run_live(self):
        policy = ai.policy()
        policy["speech"] = ["maya-tamil-8bit"]
        policy["limits"]["maya-tamil-8bit"] = dict(policy["limits"]["speech"],
            digest="22a0b2b34617cb09fe95d6fb5cbeed55269845a35eb5a6692230ea08dfa1c99f")
        with patch.dict(os.environ, STUDIO_POLICY=json.dumps(policy)), self.assertRaisesRegex(ValueError, "Maya"):
            ai.policy()
        policy["voices"] = {"Sulafat": "Jahnavi", "Charon": "Vasant"}
        with patch.dict(os.environ, STUDIO_POLICY=json.dumps(policy)):
            self.assertEqual(ai.policy()["speech"], ["maya-tamil-8bit"])
            with patch.dict(os.environ, DRY_RUN="false"), self.assertRaisesRegex(ValueError, "sandbox"):
                ai.policy()

    def test_demonstration_keeps_one_read_across_cutaway_but_pauses_for_prediction(self):
        engine = TTSEngine(output_dir=self.root, purpose="short", expressive_voice="Charon")
        lines = ["இங்கே பாருங்க.", "வால்வு திறக்குது.", "எண்ணெய் உள்ளே வருது.", "திரும்பி வருமா?"]
        scenes = [dict(sentences=[line], section="Explanation") for line in lines]
        with patch.object(engine._narrator, "synthesize") as speak, patch.object(engine, "_duration", return_value=4):
            takes = engine.generate_scene_audio(scenes, "jack")
        self.assertEqual([c.args[0] for c in speak.call_args_list], [" ".join(lines[:3]), lines[3]])
        self.assertEqual([idx for take in takes for idx, _ in take.shot_weights], [0, 1, 2, 3])

    def test_documentary_question_and_answer_get_distinct_direction_and_time(self):
        engine = TTSEngine(output_dir=self.root, purpose="facts", expressive_voice="Charon")
        lines = ["படகு ஏன் மேலே போகிறது?", "தண்ணீர் உயர்கிறது.", "அதுதான் பதில்!"]
        scenes = [dict(sentences=[line], section="Deep Dive") for line in lines]
        audio = io.BytesIO()
        with wave.open(audio, "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", ""))
            wav.writeframes(b"\x00\x20" * 24000)
        with patch.object(ai,"invoke",return_value=base64.b64encode(audio.getvalue()).decode()) as invoke:
            takes = engine.generate_scene_audio(scenes,"delivery")
        jobs = [call.args[1] for call in invoke.call_args_list]
        self.assertEqual([job["text"] for job in jobs],lines)
        self.assertEqual([job["mood"] for job in jobs],["invite","connect","discover"])
        self.assertGreater(takes[0].gap_after_s,takes[1].gap_after_s)
        self.assertEqual(takes[-1].gap_after_s,0)

    def test_interrupted_speech_resumes_pickup_and_never_replays_two_failed_reads(self):
        engine = TTSEngine(output_dir=self.root, purpose="story", expressive_voice="Sulafat")
        scenes = [dict(sentences=["சாவி எங்கே?"], section="Story", reply=True)]
        generated = []
        def voice(role, job):
            self.assertEqual(role, "speech")
            generated.append((job["speaker"], job["pickup"]))
            clip = io.BytesIO()
            with wave.open(clip, "wb") as wav:
                wav.setparams((1, 2, 24000, 0, "NONE", ""))
                wav.writeframes(b"\x00\x20" * 24000)
            return base64.b64encode(clip.getvalue()).decode()
        with patch.object(ai, "invoke", side_effect=voice), patch.object(caption_engine, "_verify_take",
                side_effect=caption_engine.TranscriptMismatch("wrong line")):
            first = engine.generate_scene_audio(scenes, "first")
            with self.assertRaises(WaitingForProvider):
                caption_engine.transcribe_voice(first, engine=Mock(), repair=Mock(side_effect=WaitingForProvider("busy")))
            retry = engine.generate_scene_audio(scenes, "retry")
            self.assertTrue(retry[0].pickup)
            with self.assertRaises(caption_engine.TranscriptMismatch):
                caption_engine.transcribe_voice(retry, engine=Mock(), repair=engine.repair_chapter)
            with self.assertRaisesRegex(RejectedOutput, "both rejected"):
                engine.generate_scene_audio(scenes, "restart")
            self.assertEqual(generated, [("a", False), ("a", True)])

    def test_discovery_failure_recovery_reuses_evergreen_choice(self):
        journal = {"cycle": {"cycle_id": "slot-1"}}
        ideas = [dict(subject="airplane wings", category="Engineering", entities="aircraft wing",
                      prediction="More lift", deciding_clue="Wingtip swirl",
                      first_result="lift", next_problem="drag",
                      concept="Why are airplane wings bent at the end?", hook="இறக்கை ஏன் வளைகிறது?",
                      structure="comparison", ending="lift", visual="wingtip changes the vortex", stakes="fuel"),
                 dict(subject="gecko adhesion", category="Biology", entities="gecko feet",
                      concept="Which forces hold a gecko to glass?", hook="பல்லி எப்படி ஒட்டுது?",
                      structure="macro reveal", ending="surface contact", visual="a toe rolls off the glass", stakes="fall"),
                 dict(subject="zipper slider", category="Everyday products", entities="zipper teeth",
                      prediction="Slider holds teeth", deciding_clue="Closed teeth stay behind",
                      first_result="rows meet", next_problem="teeth must resist sideways pull",
                      concept="How does one slider join both rows?", hook="பற்கள் எப்படி சேருது?",
                      structure="cutaway", ending="interlock", visual="teeth meet inside a slider", stakes="closure")]
        journal["content_history"] = {"first": dict(concept="Why do airplanes have curved wing tips?")}
        with patch("trend_research.tamil_leads", side_effect=TimeoutError), \
                patch("studio_ai.generate", return_value=json.dumps(ideas)) as generate:
            for _ in range(2):
                self.assertEqual(strategy.discover("short", journal), ideas[2:])
            generate.assert_called_once()

    def test_episode_carries_unresolved_clues_and_cast(self):
        state = dict(series_id="s", next_part_index=1, series_bible={"cast": {"Meena": "red", "Ravi": "blue"}},
                     parts=[{}, {"summary": "open the box"}, {}], continuity_state={"pending": ["lost key"]})
        handoff = dict(season_id="s", episode_number=2, characters_introduced=[], resolved=["lost key"],
                       pending=["empty case"], clues=["dust"], events=["opened box"])
        scene = dict(speaker="Meena", characters=["Meena"], location="shop", narration="யார்?")
        episode = dict(series_id="s", part_number=2, outline=state["parts"][1], series_bible=state["series_bible"],
                       continuity_state=handoff, scenes=[scene], hook="யார்?")
        strategy.check_episode(episode, state)
        with self.assertRaises(RejectedOutput):
            strategy.check_episode(dict(episode, scenes=[dict(scene, speaker="stranger")]), state)
        handoff["resolved"] = ["a different clue"]
        with self.assertRaises(RejectedOutput):
            strategy.check_episode(episode, state)

    def test_journal_retrieval_preserves_word_order_and_rejects_retractions_and_gaps(self):
        text = "The small gecko releases its foot from the glass by peeling back individual toes."
        index = {}
        for pos, word in enumerate(text.split()):
            index.setdefault(word, []).append(pos)
        article = dict(title="Adhesion", doi="https://doi.org/10.1234/test", is_retracted=False,
                       primary_location={"source": {"type": "journal"}}, abstract_inverted_index=index)
        with patch("reference_research._get") as get:
            get.return_value.json.return_value = {"results": [article, dict(article, is_retracted=True),
                dict(article, abstract_inverted_index={**index, "missing": [123]})]}
            pages = reference_research.journal_pages("gecko adhesion")
            self.assertEqual([p["sentences"] for p in pages], [[text]])

    def test_short_research_abstains_before_script_or_media_on_missing_sources(self):
        with patch.object(strategy, "discover", return_value=[dict(subject="Moon", category="Space")]), \
                patch("fact_short.short_pages", return_value=[dict(url="https://en.wikipedia.org")]), \
                patch("fact_short._produce_topic") as write, self.assertRaises(RejectedOutput):
            try:
                studio.make_vertical("2027-01-01", "short", dict(cycle={"cycle_id": "slot-test"}))
            finally:
                write.assert_not_called()

    def test_no_revision_budget_stops_on_low_pacing(self):
        scores = dict.fromkeys(editorial_review.CRITERIA, 10)
        scores["pacing"] = 7
        verdict = json.dumps(dict(scores=scores, warnings=[], fixes=["scene 3 drags"], unsupported_claims=[]))
        revise = Mock()
        with patch.dict(os.environ, STUDIO_VERTICAL_REVISIONS="0"), \
                patch("editorial_review.request", return_value=verdict) as review, \
                self.assertRaisesRegex(RejectedOutput, "pacing"):
            editorial_review.approve(Mock(), "serialized fiction", {}, {}, revise, factual=False, vertical=True)
        revise.assert_not_called()
        review.assert_called_once()

    def test_episodic_studio_dry_run_reuses_review_without_advancing_story(self):
        engine = instagram_story_engine.InstagramStoryEngine()
        engine.state_file = self.root / "draft.json"
        part = dict(part_number=1, summary="open the box", title="Key", hook="who", cliffhanger="lock")
        state = dict(series_id="series", next_part_index=0, published=[], theme="Mystery",
                     series_tamil_title="சாவி", one_line_hook="box", parts=[part, dict(part, part_number=2)],
                     series_bible=dict(cast={"Meena": "green", "Ravi": "red"}, locations="shop",
                                       relationships="siblings", arc="find the key", secret="empty box"))
        engine.save_state(state)
        source = self.comedy()["scenes"]
        scenes = []
        for i in range(6):
            narration = f"மீனா கடைக்குள் வந்து அங்கே இருந்த பழைய மரப் பெட்டியைத் திறக்க முயன்றாள். தம்பி அதைப் பார்த்தபடி வெளியே நின்றான். காட்சி {i}."
            scenes.append(dict(source[i%5], scene_number=i+1, duration_seconds=9, narration=narration, speaker="narrator",
                               objective=f"clue {i}", characters=["Meena"], location="shop", lighting="warm",
                               environment="shop", movement="approaches", interaction="opens lid",
                               animation_prompt=f"lid swings to position {i}"))
        episode = dict(part_number=1, scenes=scenes, part_title="சாவி", caption="கற்பனை",
                       hook=scenes[0]["narration"], continuity_state=dict(characters_introduced=["Meena"],
                       character_status="inside", events=["lid opens"], resolved=["box opened"],
                       clues=["dust"], pending=["where is key"], next_start="dust"))
        editorial = dict(scores=dict.fromkeys(studio.CRITERIA, 9), fixes=[], warnings=[], unsupported_claims=[])
        idea = dict(subject="old box", hook="சாவி எங்கே?", category="Mystery", entities="siblings",
                    structure="choice", concept="empty case", ending="key missing", visual="lid lifts", stakes="trust")
        with patch("automation_runner.InstagramStoryEngine", return_value=engine), \
                patch.dict(os.environ, PRODUCTION_FORMAT="instagram"), \
                patch("studio_ai.invoke", side_effect=[json.dumps([idea]*3), json.dumps(episode),
                    json.dumps(editorial), json.dumps(direction(6)), '{"safe":true,"issues":[]}']) as invoke, \
                patch("instagram_story_engine.direct_shots", side_effect=lambda scenes, _: scenes), \
                patch("instagram_story_engine.vertical_motion.directed_plan"), \
                patch("automation_runner.render_instagram_reel", return_value=self.root / "test.mp4"), \
                patch.object(engine, "mark_part_complete") as advance:
            for _ in range(2):
                result = automation_runner.run_instagram_pipeline(skip_upload=True,
                    studio_journal={"cycle": {"cycle_id": "slot-A"}})
                self.assertTrue(result["success"], result["error"])
            self.assertEqual([call.args[0] for call in invoke.call_args_list], ["writer", "writer", "editor", "editor", "moderation"])
            self.assertEqual(engine.load_state()["next_part_index"], 0)
            advance.assert_not_called()

    def test_studio_short_discovery_to_review_and_render_retry(self):
        journal = {"cycle": {"cycle_id": "slot-A"}}
        idea = dict(subject="Kallanai Dam", category="Engineering", concept="river diversion", entities="dam",
                    prediction="Water stops", deciding_clue="Current continues",
                    first_result="water rises", next_problem="distribute water",
                    hook="தண்ணீர் எங்கே?", structure="cutaway", ending="channel", visual="flow splits", stakes="harvest")
        urls = [fact_short.OFFICIAL["kallanai"][1], "https://en.wikipedia.org/wiki/Kallanai_Dam"]
        packet = dict(topic="How does the dam work?", category="Engineering", sources=urls, evidence=[
            dict(note="Water flows past the dam.", sources=[urls[0]]),
            dict(note="The barrier spans the river carrying water.", sources=[urls[1]])])
        fixture = self.comedy()
        raw = {k: fixture[k] for k in fact_short._sheet_schema(False)["properties"]}
        raw.update(topic="Kallanai Dam", hooks=[idea["hook"], "ஏன் இங்கே?", "எந்த வழி?"])
        motions = []
        lines = [idea["hook"],
                 "ஒரு பக்கம் நின்று பார்த்தால் கரை மட்டும் தெரிகிறது. கொஞ்சம் மேலிருந்து பார்க்கலாமா? இந்தக் காட்சியில் முதலில் என்ன தெரிகிறது? வலது ஓரத்தில் தெரியும் அந்தச் சின்ன வளைவை மட்டும் இப்போது மனதில் வைத்துக் கொள்ளுங்கள்.",
                 "இப்போது விரலால் அந்தக் கோட்டைத் தொடர்ந்து பாருங்கள். நாம் நின்றிருந்த இடம் எங்கே இருக்கிறது? எதிரில் இருக்கும் கரை வரை கண்களால் போய்ப் பாருங்கள்.",
                 "இங்கே படத்தை அப்படியே நிறுத்தலாம். இந்த அணையைப் பக்கத்திலிருந்து பார்த்தபோது கவனிக்காத ஒரு விஷயத்தை இப்போது பார்த்தீர்களா? இன்னொரு முறை சுற்றிப் பார்ப்போம்.",
                 "முதலில் பார்த்த அதே காட்சிக்குத் திரும்புவோம். இப்போது அந்தக் கோடு எங்கே தொடங்கி எங்கே முடிகிறது என்று உங்களால் சொல்ல முடியுமா? இதுதான் கல்லணை."]
        for i, (s, beat) in enumerate(zip(raw["scenes"], fact_short.BEATS)):
            motions.append(json.dumps(s.pop("motion")))
            s.update(beat=beat, evidence_ids=[0, 1], overlay_text="Dam", characters=[],
                     objective=f"angle {i}", movement="flow", interaction="current splits", environment="river",
                     animation_prompt=f"water moves to channel {i}", narration=lines[i])
        audit = json.dumps(dict(checks=[dict(scene=0, status="supported", sources=[0, 1], issues=[])]))
        card = json.dumps(dict(scores=dict.fromkeys(studio.CRITERIA, 9), fixes=[], warnings=[], unsupported_claims=[]))
        with patch("trend_research.tamil_leads", return_value=[]), \
                patch("fact_short.short_pages", return_value=[dict(url=urls[0], official=True), dict(url=urls[1])]), \
                patch.object(gemini_engine.GeminiEngine, "reference_first_short", return_value=packet) as lookup, \
                patch("studio_ai.invoke", side_effect=[json.dumps([idea]*3), json.dumps(raw), *motions,
                      card, *([audit]*5), json.dumps(dict(direction(5), arc=investigation())),
                      '{"safe":true,"issues":[]}']) as invoke, \
                patch("fact_short.render_instagram_reel", side_effect=[WaitingForProvider("audio"), self.root/"clip.mp4"]):
            with self.assertRaises(WaitingForProvider):
                fact_short.produce("2027-01-01", journal=journal)
            calls = invoke.call_count
            _, sheet = fact_short.produce("2027-01-01", journal=journal)
            self.assertEqual(invoke.call_count, calls)
            lookup.assert_called_once()
            self.assertEqual(sheet["editorial_review"]["status"], "APPROVED")
            self.assertNotIn("content_history", journal)
            studio.verify_vertical(sheet, "short", "2027-01-01", {})
            receipt = sheet["editorial_review"]
            audience_quality.require_report(receipt, sheet["scenes"], True)
            receipt["quality_report"]["arc"]["proof"] = 2
            with self.assertRaisesRegex(RejectedOutput, "linked discovery"):
                audience_quality.require_report(receipt, sheet["scenes"], True)

    def test_only_confirmed_receipt_links_content_to_metrics(self):
        row = dict(category="Space", content_id="id", hook="why", structure="before after", duration=46)
        journal = dict(content_history={"id": row}, last_receipts={},
                       cycle={"last_successful_publication": {"at": "2027-01-01T00:00:00+00:00"}})
        plan = {"short": dict(content_id="id", feedback_category="Space", description="Moon #Space")}
        studio_feedback.remember(journal, plan)
        self.assertNotIn("published", row)
        self.assertNotIn("published_copy", row)
        journal["last_receipts"]["shorts"] = dict(id="media", sha256="hash")
        studio_feedback.remember(journal, plan)
        self.assertEqual(journal["studio_publications"]["YouTube:media"]["content_id"], "id")
        self.assertEqual(row["media_id"], "media")
        self.assertEqual(row["published_copy"]["description"], "Moon #Space")

    def test_release_narration_covers_every_approved_word_in_order(self):
        scenes = [dict(narration="மணி அடித்தது."), dict(narration="பதில் இல்லை.")]
        script = "[SECTION: Hook]\nமணி அடித்தது.\n[SECTION: Conclusion]\nபதில் இல்லை."
        studio.verify_narration(script, scenes, documentary=True)
        for altered in (scenes[::-1], scenes[:1], scenes + scenes, [scenes[0], dict(narration="பதில் வந்தது.")]):
            with self.assertRaisesRegex(ValueError, "differs"):
                studio.verify_narration(script, altered, documentary=True)
        with self.assertRaisesRegex(ValueError, "differs"):
            studio.verify_narration("0. " + script, scenes, documentary=True)
        with self.assertRaisesRegex(ValueError, "differs"):
            studio.verify_narration(script, scenes)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        policy = {k: [k] for k in ("writer", "editor", "seo", "seo_review", "asr", "speech",
                                   "av_review", "moderation")}
        policy["writer"].append("backup")
        policy["voices"] = dict(Charon="a", Sulafat="b")
        self.enterContext(patch.object(ai, "_unavailable", set()))
        policy["limits"] = {m: dict(minute=2, day=3, month=4, digest=m, context=32768)
                            for names in policy.values() for m in names}
        policy["qualified_for_tamil_and_commercial_use"] = True
        self.enterContext(patch.dict(os.environ, STUDIO_MODE="local", STUDIO_HOME=str(self.root),
            STUDIO_POLICY=json.dumps(policy), DRY_RUN="true", STUDIO_RECOVERY="false", PRODUCTION_FORMAT="shorts",
            GITHUB_SHA="test", STUDIO_STAGE_DIR=str(self.root), STAGING_CAMPAIGN="false", TTS_PROVIDER="local",
            COST_MODE="ZERO_BUDGET", ENABLE_YOUTUBE_SHORTS="true", ENABLE_INSTAGRAM_REELS="false",
            ENABLE_YOUTUBE_LONG_VIDEO="false", ENABLE_AUTONOMOUS_PUBLISHING="true", PRODUCTION_PHASE="PHASE_3",
            AUTOMATION_STATE_GIT="", GEMINI_API_KEY=""))
        self.enterContext(patch.object(delivery, "BUNDLE", self.root / "bundle"))
        self.enterContext(patch.object(delivery, "JOURNAL", self.root / "journal.json"))
        self.enterContext(patch("studio.config.TEMP_DIR", self.root))
        self.enterContext(patch("studio.Manager.guard"))

    def test_preflight_retries_without_spending_or_claiming(self):
        now = daily_cycle.scheduled_time("2026-12-31")
        with patch("studio_ai.requests.Session") as factory, patch("studio_ai._worker", return_value="ready"):
            session = factory.return_value.__enter__.return_value
            session.get.return_value.json.return_value = {"models": [
                dict(name=m, digest=m) for m in ai.policy()["limits"] if m != "writer"]}
            info = session.post.return_value.json
            info.return_value = {"capabilities": ["completion"]}
            with self.assertRaisesRegex(WaitingForProvider, "seo, seo_review"):
                studio.prepare({}, now, "first")
            saved = delivery.read(delivery.JOURNAL)
            self.assertEqual(saved, {"preflight_day": "2026-12-31"})
            self.assertFalse((self.root / "usage.db").exists())
            info.return_value = {"capabilities": ["completion", "vision"]}
            with patch.dict(os.environ, STUDIO_RECOVERY="true"), \
                    patch.object(studio, "make_vertical", side_effect=WaitingForProvider) as make, \
                    self.assertRaises(WaitingForProvider):
                studio.prepare(saved, now, "second")
            make.assert_called_once()
            with patch.object(ai, "_ollama", return_value="text") as send:
                ai.invoke("writer", {})
                self.assertEqual(send.call_args.args[0], "backup")

    def test_asr_decodes_recording_without_metadata_or_script(self):
        clip = io.BytesIO()
        with wave.open(clip, "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", ""))
            wav.writeframes(b"\x00\x20" * 24000)
        recognizer = Mock()
        recognizer.transcribe.return_value = ([SimpleNamespace(words=[
            SimpleNamespace(start=.1, end=.9, word=" நிலா")])], None)
        with patch.dict(sys.modules, faster_whisper=SimpleNamespace(WhisperModel=Mock(return_value=recognizer))):
            result = studio_media.transcribe(self.root, dict(audio=base64.b64encode(clip.getvalue())))
        samples, = recognizer.transcribe.call_args.args
        self.assertEqual(samples.shape, (16000,))
        self.assertAlmostEqual(float(samples[500]), .25, places=4)
        self.assertEqual(json.loads(result)[0]["text"], "நிலா")

    def test_import_without_google_genai(self):
        subprocess.run([sys.executable, "-c", """
import sys
sys.modules['google.genai'] = None
import studio, gemini_engine, instagram_story_engine
assert gemini_engine.GeminiEngine().client is None
assert instagram_story_engine.InstagramStoryEngine().client is None
"""], check=True)

    def test_dynamic_season_and_continuity(self):
        engine = instagram_story_engine.InstagramStoryEngine()
        engine.state_file = self.root / "season.json"
        with patch.object(engine, "generate_series_outline", return_value={
                "parts": [{"part_number": 1}], "one_line_hook": "A new clue"}) as write, \
                patch("first_season.outline", side_effect=AssertionError):
            self.assertEqual(engine.ensure_active_series(), engine.ensure_active_series())
            write.assert_called_once()

    def test_outage_budget_and_circuit_persist(self):
        with patch("studio_ai._ollama", side_effect=[TimeoutError(), "ok", "ok"]) as send:
            for _ in range(2):
                self.assertEqual(gemini_engine._generate_with_retry(None, "local", "test"), "ok")
            with self.assertRaises(WaitingForProvider):
                ai.invoke("writer", {})
            self.assertEqual([c.args[0] for c in send.call_args_list], ["writer", "backup", "backup"])
        with closing(sqlite3.connect(self.root / "usage.db")) as db:
            self.assertEqual(db.execute("SELECT count(*),sum(fallback) FROM calls").fetchone(), (3, 2))

    def test_limits_reset_independently(self):
        limits = dict(minute=1, day=2, month=3)
        def charge(t):
            return ai.reserve("voice", "speech", limits, False, t)
        self.assertEqual([charge(t) for t in (0, 30, 62, 122, 86400, 86500, 32*86400)],
                         [True, False, True, False, True, False, True])

    def test_approval_requires_independent_model_and_moderation(self):
        card = json.dumps(dict(scores=dict.fromkeys(editorial_review.CRITERIA, 9),
                               warnings=[], unsupported_claims=[], fixes=[]))
        with patch("studio_ai._ollama", side_effect=[card, '{"safe":false,"issues":["copied"]}']) as ask, \
                self.assertRaises(RejectedOutput):
            editorial_review.approve(gemini_engine.GeminiEngine(), "fiction", {}, {}, Mock(), factual=False)
        self.assertEqual([c.args[0] for c in ask.call_args_list], ["editor", "moderation"])
        policy = ai.policy()
        policy["limits"]["editor"]["digest"] = "backup"
        with patch.dict(os.environ, STUDIO_POLICY=json.dumps(policy)), self.assertRaises(ValueError):
            ai.policy()

    def test_short_needs_cited_sources_not_just_a_bibliography(self):
        urls = ["https://en.wikipedia.org/a", "https://ta.wikipedia.org/b", "https://science.nasa.gov/moon"]
        evidence = [dict(note="facts", sources=[url]) for url in urls]
        for refs in ([0], [0, 1], [0, -1], [0, True], [0, 2, 2], None):
            with self.assertRaises(RejectedOutput):
                editorial_review.check_short_sources([dict(evidence_ids=refs)], evidence, urls)
        editorial_review.check_short_sources([dict(evidence_ids=[0, 2])], evidence, urls)

    def test_short_audit_sees_only_the_cited_evidence_for_each_shot(self):
        urls = ["https://a.org", "https://b.org"]
        context = dict(sources=urls, evidence=[dict(note=n, sources=[url]) for n, url in
                       zip(("first source", "second source"), urls)])
        draft = dict(scenes=[dict(narration="hook?"), dict(narration="second claim", evidence_ids=[1]),
                             dict(narration="first claim", evidence_ids=[0])])
        card = dict(scores=dict.fromkeys(editorial_review.CRITERIA, 10), warnings=[], unsupported_claims=[], fixes=[])
        transition = dict(checks=[dict(scene=0, status="no_claim", sources=[], issues=[])])
        claim = dict(checks=[dict(scene=0, status="supported", sources=[0], issues=[])])
        with patch("editorial_review.request", side_effect=list(map(json.dumps, [card, transition, claim, claim, direction(3)]))) as ask, \
                patch("studio_ai.moderate", return_value=ai.identity(draft)):
            editorial_review.approve(Mock(), "facts Short", draft, context, Mock(), factual=True, vertical=True)
        second = ask.call_args_list[2].args[1]
        self.assertIn("second source", second)
        self.assertNotIn("first source", second)
        self.assertNotIn("first claim", second)

    def test_claim_audit_rejects_incomplete_checks_and_unlinked_digits(self):
        notes = ["In 1990 there were 12 wells.", "In 2020 there were 7 wells."]
        scenes = [dict(narration="1990ல் பன்னிரண்டு கிணறுகள்.", evidence_ids=[0])]
        check = dict(scene=0, sources=[0], status="supported", issues=[])
        def evaluate(checks):
            return editorial_review.claim_issues(json.dumps(dict(checks=checks)), scenes, notes)
        self.assertEqual(evaluate([check]), [])
        for checks in ([], [check, check], [dict(check, scene=1)], [dict(check, sources=[True])]):
            with self.assertRaises(RejectedOutput):
                evaluate(checks)
        self.assertTrue(evaluate([dict(check, sources=[1])]))
        self.assertTrue(evaluate([dict(check, sources=[], status="no_claim")]))
        scenes[0]["overlay_text"] = "13 wells"
        self.assertTrue(evaluate([check]))
        scenes[0].update(evidence_ids=[0, 1], overlay_text="2020: 12 wells.")
        self.assertTrue(evaluate([dict(check, sources=[0, 1])]))
        scenes[0]["overlay_text"] = "2020: 7 wells."
        self.assertEqual(evaluate([dict(check, sources=[0, 1])]), [])

    def test_factual_rewrite_must_pass_new_evidence_check(self):
        from generate_once import _verified_review

        good = dict(scores=dict.fromkeys(editorial_review.CRITERIA, 9), warnings=[], unsupported_claims=[], fixes=[])
        bad = dict(scene=0, sources=[0], status="unsupported", issues=["fabricated cause"])
        fixed = dict(bad, status="supported", issues=[])
        draft = {"scenes": [dict(narration="வறட்சியால் குறைந்தது.")]}
        corrected = {"scenes": [dict(narration="காரணம் தெரியவில்லை.")]}
        revise = Mock(return_value=corrected)
        replies = [good, dict(checks=[bad]), good, dict(checks=[fixed]), direction(1), dict(safe=True, issues=[])]
        urls = ["https://example.org/research"]
        topic = {"sources": urls, "evidence": [{"note": "The cause is unknown.", "sources": urls}]}
        with patch("studio_ai._ollama", side_effect=list(map(json.dumps, replies))) as ask, \
                patch("studio_ai.reserve", return_value=True), patch("studio_ai.health"):
            result, receipt = editorial_review.approve(gemini_engine.GeminiEngine(), "documentary", draft,
                topic, revise, factual=True)
        self.assertEqual(result, corrected)
        self.assertEqual(receipt["scene_citations"], [[0]])
        self.assertEqual(receipt["quality_report"]["revision_history"][0]["factual_verification"], "failed")
        self.assertTrue(_verified_review(topic, result, receipt))
        self.assertFalse(_verified_review(topic, result, dict(receipt, scene_citations=[[]])))
        legacy = dict(receipt, digest=editorial_review.fingerprint([topic, result]))
        del legacy["scene_citations"]
        self.assertFalse(_verified_review(topic, result, legacy))
        self.assertIn("fabricated cause", revise.call_args.args[1])
        self.assertEqual([call.args[0] for call in ask.call_args_list], ["editor"]*5 + ["moderation"])

    def test_restore_verified_media_or_stop(self):
        path = self.root / "track.wav"
        path.write_bytes(b"original")
        def recover():
            return campaign.stage("audio", "a", self.fail, lambda _: [path])
        campaign.stage("audio", "a", lambda: "done", lambda _: [path])
        path.write_bytes(b"changed")
        self.assertEqual(recover(), "done")
        self.assertEqual(path.read_bytes(), b"original")
        (self.root / ai.file_digest(path)).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            recover()

    def test_scoring_pause_does_not_shift_timing(self):
        cues = score_cues([SimpleNamespace(visual_shots=[(0, 4), (1, 5)])],
                          [{}, {"beat": "surprise"}], "playful")
        self.assertEqual(sum(t for t, _ in cues), 9)
        self.assertIn((.45, "silence"), cues)

    def test_only_bad_motion_repaired_and_rechecked_before_speech(self):
        motion = dict(set="workbench", move="locked", layers=[
            dict(name="hand", art="hand", poses=[[130, 330, 1, 0], [325, 350, 1, 0]]),
            dict(name="ball", art="E 334455 0 0 43 43", poses=[[300, 340, 1, 0], [260, 420, 1, 0]])])
        scenes = [dict(narration="First", motion=motion), dict(narration="Second", motion={})]
        with patch("studio_ai.generate", return_value=json.dumps(motion)) as ask:
            ai.repair_motion(scenes)
        ask.assert_called_once()
        self.assertIs(scenes[0]["motion"], motion)
        self.assertEqual(scenes[1], dict(narration="Second", motion=motion))
        with patch("studio_ai.generate", return_value="{}") as ask, self.assertRaises(RejectedOutput):
            ai.repair_motion([dict(narration="Bad motion")])
        ask.assert_called_once()

    def test_local_review_receives_real_path_not_script_only(self):
        video = self.root / "film.mp4"
        video.write_bytes(b"test")
        card = json.dumps(dict(scores={k: dict(score=10, observation="0:02") for k in render_review.DIMENSIONS},
                               defects=["misleading image"]))
        captions = video.with_suffix(".ta.srt")
        captions.write_text("words")
        with patch("render_review.check_encoding", return_value=60), patch("render_review.playback_proxies"), \
                patch("render_review.check_scene_motion"), patch("render_review._review_asset") as upload, \
                patch("studio_ai._worker", return_value=card) as worker, self.assertRaises(RejectedOutput):
            render_review.playback_proxies.return_value = {}
            render_review.review_export(video, "short", {}, captions)
        upload.assert_not_called()
        self.assertEqual(worker.call_args.args[1]["video"], str(video.resolve()))

    def test_recovery_timer_does_not_claim_new_day(self):
        with patch.dict(os.environ, STUDIO_RECOVERY="true"), patch.object(studio, "make_vertical") as make:
            self.assertIsNone(studio.prepare({}, daily_cycle.scheduled_time("2026-12-31"), "retry"))
            make.assert_not_called()

    def test_sandbox_cannot_deliver(self):
        with patch.object(delivery, "deliver") as deliver, self.assertRaises(ValueError):
            studio.publish({"approved_manifest": "valid"}, "valid")
        deliver.assert_not_called()

    def test_lessons_exclude_retries_other_formats_and_current_cycle(self):
        def review(cycle, scene, attempt=1, brand="facts Short", failed=True):
            folder = self.root / cycle
            folder.mkdir(exist_ok=True)
            (folder / f"{scene}.quality.json").write_text(json.dumps(dict(
                scene_key=scene, format=brand, attempt=attempt,
                failed_criteria=["originality", "untrusted text"] if failed else [])))

        with patch.dict(os.environ, PRODUCTION_CYCLE_ID="today"):
            review("first", "one")
            review("retry", "one")
            review("first", "revision", attempt=2)
            review("second", "other", brand="documentary")
            review("today", "current")
            self.assertEqual(audience_quality.lessons("facts Short"), "")
            review("yesterday", "two")
            hint = audience_quality.lessons("facts Short")
            self.assertIn("underlying puzzle", hint)
            self.assertNotIn("untrusted", hint)
            for i in range(10):
                review("recent", f"success{i}", failed=False)
            self.assertEqual(audience_quality.lessons("facts Short"), "")

    def test_discovery_needs_four_distinct_comparable_publications(self):
        row = dict(platform="Instagram", role="vertical", content_type="episodic Reel", category="Comedy",
                   window_days=7, duration=100, metrics=dict(avg_watch_seconds=40))
        rows = {str(i): dict(row, media_id=str(i)) for i in range(3)}
        rows.update(duplicate=rows["1"], other=dict(row, media_id="4", content_type="explainer Reel"),
                    early=dict(row, media_id="5", window_days=1))
        with patch.object(studio.config, "STATE_DIR", self.root):
            path = self.root / "feedback.json"
            path.write_text(json.dumps(rows))
            self.assertEqual(strategy.feedback("vertical"), [])
            rows["6"] = dict(row, media_id="6", duration=50)
            path.write_text(json.dumps(rows))
            examples = strategy.feedback("vertical")
            self.assertEqual([(r["sample_size"], r["watch_percent"]) for r in examples], [(4,40), (4,80)])

    def test_feedback_needs_comparable_measured_history(self):
        now = daily_cycle.scheduled_time("2026-12-31")
        rows = {str(i): dict(platform="YouTube", content_type="Short", category="Space",
                 media_id=str(i), published=daily_cycle.scheduled_time(f"2026-12-{10+i}").isoformat())
                for i in range(4)}
        with patch.dict(os.environ, DRY_RUN="false"), patch.object(studio.config, "STATE_DIR", self.root), \
                patch("studio_feedback.measure", side_effect=[
                    dict(avg_percentage_viewed=p) for p in (30, 85, 84, 86)]) as ask:
            for _ in range(2):
                studio_feedback.collect({"studio_publications": rows}, now)
            self.assertEqual(ask.call_count, 4)
            self.assertIn("shorter setup", creative_hint("YouTube", "Short", "Space"))
            self.assertEqual(creative_hint("YouTube", "documentary", "Space"), "")

    def test_repeated_audience_pattern_guides_only_comparable_pitches(self):
        rows = {}
        for i in range(6):
            rows[str(i)] = dict(platform="YouTube", role="short", content_type="Short",
                category="Engineering", media_id=str(i), duration=60, published=f"2027-01-0{i+1}",
                window_days=7, hook="இது எப்படி?" if i<3 else "இது ஏன்?",
                metrics=dict(views=1000 if i<3 else 2000, avg_percentage_viewed=70 if i<3 else 80,
                             shares=10 if i<3 else 30, likes=40))
        with patch.object(studio.config, "STATE_DIR", self.root), patch.dict(os.environ, DRY_RUN="false"):
            path = self.root/"feedback.json"
            path.write_text(json.dumps(rows))
            studio_feedback.collect({}, daily_cycle.scheduled_time("2027-01-15"))
            report = json.loads((self.root/"audience-patterns.json").read_text())
            self.assertEqual([r["opening"] for r in report["experiments"]], ["why"])
            self.assertIn("why a familiar", creative_hint("YouTube", "Short", "Engineering"))
            self.assertNotIn("why a familiar", creative_hint("YouTube", "documentary", "Engineering"))
            rows["4"]["metrics"]["shares"] = rows["5"]["metrics"]["shares"] = 0
            self.assertFalse(strategy.opening_experiments(rows.values()))
            rows["4"]["metrics"]["shares"] = rows["5"]["metrics"]["shares"] = 30
            rows["4"]["metrics"]["avg_percentage_viewed"] = rows["5"]["metrics"]["avg_percentage_viewed"] = 40
            self.assertFalse(strategy.opening_experiments(rows.values()))
            rows["4"]["media_id"] = "3"
            self.assertFalse(strategy.opening_experiments(rows.values()))

    def test_documentary_mix_does_not_require_spoken_section_headings(self):
        sheet = dict(FINAL_APPROVED_SCRIPT="[SECTION: Hook]\nஎப்படி?\n[SECTION: Conclusion]\nஇப்படி.")
        cue = dict(start=0, end=2, text="எப்படி? இப்படி.")
        with patch("render_review.subprocess.run", return_value=Mock(stdout=b"sound")), \
                patch.object(ai, "invoke", return_value=json.dumps([cue])):
            self.assertEqual(render_review.check_final_dialogue("film.mp4", "long", sheet, 3),
                             ai.identity(["எப்படி", "இப்படி"]))

    def test_manual_cloud_trial_only_bypasses_first_sandbox_clock(self):
        now = daily_cycle.scheduled_time("2026-12-31").replace(hour=8)
        with patch.dict(os.environ, STUDIO_MANUAL_TRIAL="true", STUDIO_DEPLOYMENT="cloud"):
            self.assertTrue(daily_cycle.due({}, now))
            self.assertTrue(daily_cycle.due({"preflight_day": "2026-12-31"}, now))
            with patch.dict(os.environ, DRY_RUN="false"):
                self.assertFalse(daily_cycle.due({}, now))

    def test_trial_requires_exact_sandbox_manifest_and_enabled_destinations(self):
        trial = dict(studio_plan=dict(dry="true", destinations=["shorts"]),
                     cycle=dict(production_status="SANDBOX_VALIDATED"), approved_manifest="expected")
        with patch("studio.manifest", return_value="expected") as verify:
            self.assertEqual(studio.verify_trial(trial), "expected")
            with self.assertRaises(ValueError):
                studio.verify_trial(dict(trial, pending={"attempted": True}))
            with patch.dict(os.environ, ENABLE_INSTAGRAM_REELS="true"), self.assertRaises(ValueError):
                studio.verify_trial(trial)
            verify.return_value = "changed"
            with self.assertRaises(ValueError):
                studio.verify_trial(trial)

    @staticmethod
    def comedy():
        lines = ["அது யாரு?", "மணி அடிச்சேன்.", "ஒரு பேய் வந்துச்சு.", "அதுவும் மணியை அடிச்சது.", "இப்ப நான் வந்துட்டேன்!"]
        scenes = []
        for i, (line, beat) in enumerate(zip(lines, fact_short.COMEDY_BEATS, strict=True)):
            motion = dict(set="workbench", move="locked", layers=[
                dict(name="hand", art="hand", poses=[[130, 330, 1, 0], [325, 350, 1, 0]]),
                dict(name="bell", art="reuse" if i else "E 334455 0 0 43 43",
                     poses=[[300, 340, 1, 0], [220+i*30, 420, 1, 0]])])
            scenes.append(dict(narration=line, beat=beat, motion=motion, duration_seconds=10 if i else 1.5,
                               speaker="visitor" if i == 2 else "lead",
                               evidence_ids=[], visual_query="brass bell", visual_prompt="strike the bell",
                               music="tension", sound_effect="bell", transition="cut", camera="locked",
                               visual_style="night", overlay_text="Who?"))
        return dict(topic="Bell", category=fact_short.COMEDY, profile=fact_short.COMEDY,
                    hooks=[lines[0], "என்ன சத்தம்?", "யார் வந்தது?"], titles=["A", "B", "C"],
                    part_title="A", thumbnail_text="யார்?", hashtags=["#கதை"], why_interesting="reversal",
                    caption="கற்பனை", evidence=[], sources=[], scenes=scenes,
                    FINAL_APPROVED_SCRIPT=" ".join(lines), FINAL_APPROVED_SCENE_PLAN=scenes)

    def test_no_cross_platform_substitution_or_missing_callback(self):
        sheet = self.comedy()
        studio.verify_preview(sheet, "short", "2027-01-01")
        with self.assertRaisesRegex(RejectedOutput, "destination"):
            studio.verify_vertical(sheet, "short", "2027-01-01", {})
        with self.assertRaisesRegex(RejectedOutput, "destination"):
            studio.verify_preview(sheet, "vertical", "2027-01-01")
        sheet["scenes"][-1]["motion"]["layers"][1]["art"] = "E 334455 0 0 43 43"
        with self.assertRaisesRegex(RejectedOutput, "visual callback"):
            studio.verify_preview(sheet, "short", "2027-01-01")

    def test_standalone_comedy_reaches_only_its_own_renderer_after_approval(self):
        sheet = self.comedy()
        raw = {k: sheet[k] for k in fact_short._sheet_schema(False)["properties"]}
        motions = [json.dumps(scene.pop("motion")) for scene in raw["scenes"]]
        approved = json.dumps(dict(scores=dict.fromkeys(studio.CRITERIA, 9),
                                   warnings=[], unsupported_claims=[], fixes=[]))
        with patch("studio_ai.invoke", side_effect=[json.dumps(raw), *motions, approved, json.dumps(direction(5)),
                                                   '{"safe":true,"issues":[]}']) as call, \
                patch("fact_short.render_instagram_reel", return_value=self.root / "short.mp4") as render:
            _, film = fact_short.studio_vertical("2027-01-01", "short", {})
        self.assertEqual([c.args[0] for c in call.call_args_list], ["writer"]*6 + ["editor", "editor", "moderation"])
        self.assertEqual(render.call_args.kwargs["purpose"], "comedy")
        self.assertEqual(film["FINAL_APPROVED_SCRIPT"], sheet["FINAL_APPROVED_SCRIPT"])
        film["scenes"][2]["speaker"] = "lead"
        with self.assertRaisesRegex(RejectedOutput, "visitor"):
            studio.verify_preview(film, "short", "2027-01-01")

    def test_english_hook_stops_before_any_drawing(self):
        sheet = self.comedy()
        raw = {k: sheet[k] for k in fact_short._sheet_schema(False)["properties"]}
        for scene in raw["scenes"]:
            del scene["motion"]
        raw["scenes"][0]["narration"] = raw["hooks"][0] = "One coconut, one moon."
        with patch("studio_ai.invoke", return_value=json.dumps(raw)) as call, \
                self.assertRaisesRegex(RejectedOutput, "Tamil narration"):
            fact_short.studio_vertical("2027-01-01", "short", {})
        call.assert_called_once()

    def test_research_skips_missing_official_page_before_writing(self):
        engine = Mock()
        wiki = dict(url="https://en.wikipedia.org")
        with patch("fact_short.fetch_pages", side_effect=[[wiki], [wiki, dict(official=True)]]) as pages:
            fact_short.reel_research(engine, daily_cycle.scheduled_time("2027-01-01").date())
        self.assertEqual(pages.call_count, 2)
        engine.reference_first_short.assert_called_once_with(fact_short.REEL, subject_hint=pages.call_args.args[0],
                                                            pitch=None)

    def test_instagram_explainer_requires_real_citations_and_not_series_metadata(self):
        sheet = self.comedy()
        sheet.update(profile=fact_short.REEL, category=fact_short.REEL)
        for scene, beat in zip(sheet["scenes"], fact_short.BEATS, strict=True):
            scene.update(beat=beat)
        with self.assertRaisesRegex(RejectedOutput, "Unsupported factual"):
            studio.verify_preview(sheet, "vertical", "2027-01-01")
        copy = seo_package.upload_fields("vertical", dict(caption="தமிழ்", opening_line="கல்லணை"))
        self.assertEqual(copy["instagram_caption"], "தமிழ்")

    def test_reel_rechecks_institutional_evidence_after_restore(self):
        sheet = self.comedy()
        urls = [fact_short.OFFICIAL["kallanai"][1], "https://en.wikipedia.org/?curid=fixture"]
        sheet.update(profile=fact_short.REEL, category=fact_short.REEL, sources=urls,
                     evidence=[dict(note=text, sources=[url]) for text, url in zip(
                         ("The dam crosses the river.", "The dam stretches across the river."), urls)])
        lines = ["அணை எங்கே?", "ஆற்றின் குறுக்கே.", "அணையைப் பாருங்கள்.", "இங்கே பாருங்கள்.", "இதுதான் அணை."]
        sheet["hooks"][0] = lines[0]
        sheet["FINAL_APPROVED_SCRIPT"] = " ".join(lines)
        for scene, beat, line in zip(sheet["scenes"], fact_short.BEATS, lines, strict=True):
            scene.update(beat=beat, narration=line, evidence_ids=[0, 1], overlay_text="Dam",
                         duration_seconds=1.5 if beat == "hook" else 12)
        studio.verify_preview(sheet, "vertical", "2027-01-01")
        sheet["sources"][0] = sheet["evidence"][0]["sources"][0] = "https://example.org/dam"
        with self.assertRaisesRegex(RejectedOutput, "institutional"):
            studio.verify_preview(sheet, "vertical", "2027-01-01")

    @staticmethod
    def timed_scores():
        return {k: dict(score=10, observation=f"00:{i%3*15:02d} observed detail about {k}")
                for i, k in enumerate(render_review.DIMENSIONS)}

    def test_sound_and_picture_each_need_full_review_coverage(self):
        scores = self.timed_scores()
        render_review.verify_observations(scores, 42)
        scores["dialogue_clarity"]["observation"] = "00:44 dialogue is clear"
        with self.assertRaisesRegex(RejectedOutput, "beyond"):
            render_review.verify_observations(scores, 42)
        scores["dialogue_clarity"]["observation"] = "00:01 dialogue is clear"
        with self.assertRaisesRegex(RejectedOutput, "Incomplete"):
            render_review.verify_observations(scores, 42)
        scores = self.timed_scores()
        scores["pronunciation"]["observation"] = "00:17 pronunciation is distinct"
        scores["dialogue_clarity"]["observation"] = "00:34 closing response sounds natural"
        with self.assertRaisesRegex(RejectedOutput, "last fifteen"):
            render_review.verify_observations(scores, 50)

    def test_mix_is_transcribed_blind_and_missing_negation_is_rejected(self):
        sheet = {"FINAL_APPROVED_SCRIPT": "விளக்கு அணையவில்லை"}
        cue = dict(start=.1, end=2, text="விளக்கு அணையவில்லை")
        with patch("render_review.subprocess.run", return_value=Mock(stdout=b"mixed wav")), \
                patch.object(ai, "invoke", side_effect=[json.dumps([cue]),
                             json.dumps([dict(cue, text="விளக்கு அணைந்தது")])]) as ask:
            result = render_review.check_final_dialogue("film.mp4", "short", sheet, 3)
            self.assertEqual(result, ai.identity(["விளக்கு", "அணையவில்லை"]))
            self.assertEqual(ask.call_args.args[1], {"audio": base64.b64encode(b"mixed wav").decode()})
            with self.assertRaisesRegex(RejectedOutput, "soundtrack differs"):
                render_review.check_final_dialogue("film.mp4", "short", sheet, 3)

    def test_voice_probe_is_blind_and_preserves_meaningful_tamil_distinctions(self):
        readings = iter(line.replace("ஒளி", "ஒலி") for _, line in voice_check.PROBES)
        def listen(job):
            self.assertEqual(set(job), {"audio"})
            return json.dumps([dict(text=next(readings))])
        with patch.object(voice_check.GeminiNarrator, "_validate"):
            result = voice_check.measure(["test"], lambda _: "YQ==", listen)
        self.assertTrue(result["diagnostic_only"])
        self.assertEqual(result["matched"], 1)

    def test_dated_creator_leads_are_optional_and_bounded(self):
        xml = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Old video</title>'
               '<published>2010-01-01T00:00:00Z</published></entry><entry><title>New topic</title>'
               f'<published>{trend_research.datetime.now(trend_research.timezone.utc).isoformat()}</published>'
               '</entry></feed>')
        with patch.dict(os.environ, STUDIO_CREATOR_CHANNELS="UC"+"a"*22+",not-a-url"), \
                patch.object(trend_research, "get_youtube_suggestions", return_value=["drawing", "ரயில் எப்படி"]), \
                patch.object(trend_research, "fresh_india_searches", return_value=["Other lead"]), \
                patch.object(trend_research.requests, "get", return_value=Mock(content=xml.encode())) as get:
            self.assertEqual(trend_research.tamil_leads(), ["ரயில் எப்படி", "New topic", "Other lead"])
            get.assert_called_once()

    def test_research_memory_uses_only_cited_notes_after_verification(self):
        report = dict(factual_verification="passed", decision="approved", final_approval="pending_media")
        row = dict(role="long", quality_report=report, topic="Canal", generation_day="2027-01-01")
        packet = dict(sources=["https://example.org"], evidence=[
            dict(note=n, sources=["https://example.org"]) for n in ("unused", "used")])
        production = dict(topic=packet, scene_citations=[[1],[1]], FINAL_APPROVED_SCENE_PLAN=[{},{}])
        research_memory.remember(production, row)
        self.assertNotIn("research", row)
        report.update(final_approval="verified")
        research_memory.remember(production, row)
        self.assertEqual(row["research"], packet["evidence"][1:])
        self.assertEqual(research_memory.leads([row])[0]["detail"], "used")

    def test_gears_keep_contact_and_opposite_two_to_one_rotation(self):
        scene = dict(narration="ஒரு சுற்று", motion=dict(set="cutaway", move="locked", layers=[
            dict(name="small", art="drive_gear", poses=[[180,360,1,0],[180,360,1,360]]),
            dict(name="large", art="driven_gear", poses=[[360,360,1,0],[360,360,1,0]])]))
        drive, driven = vertical_motion.directed_plan([scene])[0][0][0]["layers"]
        for t in (0, .25, .5, .9, 1):
            x, y, _, angle = illustration.interpolate(drive["poses"], t)
            x2, y2, _, angle2 = illustration.interpolate(driven["poses"], t)
            self.assertEqual((x2-x, y2-y), (180, 0))
            self.assertAlmostEqual(angle+2*(angle2-7.5), 0)
        scene["motion"]["layers"][0]["poses"][1][0] += 10
        with self.assertRaisesRegex(RejectedOutput, "drift"):
            vertical_motion.directed_plan([scene])

    def test_wrong_channel_and_meta_error_are_redacted(self):
        env = dict(YOUTUBE_CHANNEL_ID="expected", YOUTUBE_CLIENT_ID="id", YOUTUBE_CLIENT_SECRET="secret",
                   YOUTUBE_REFRESH_TOKEN="refresh", INSTAGRAM_IG_USER_ID="123", INSTAGRAM_ACCESS_TOKEN="access")
        with patch.dict(os.environ, env), patch.object(account_check, "Credentials"), \
                patch.object(account_check.requests, "get") as get:
            get.return_value.status_code = 200
            get.return_value.json.side_effect = [{"items":[{"id":"other"}]},
                                                 {"error":{"code":200,"message":"secret"}}]
            self.assertEqual(account_check.check(["shorts","youtube","instagram"]),
                             {"youtube":"channel_mismatch", "instagram":"read_failed_200_200"})
            self.assertEqual(get.call_count, 2)

    def test_freeze_resume_and_tamper_before_publication(self):
        journal = {}
        now = daily_cycle.scheduled_time("2026-12-31")
        def build(day, role, journal):
            self.assertEqual(role, "short")
            folder = delivery.BUNDLE
            master = folder / "short.mp4"
            master.write_bytes(b"movie")
            sha = ai.file_digest(master)
            for lang in ("ta", "en"):
                (folder / f"short.{lang}.srt").write_text("cues")
            report = dict(status="APPROVED", role="short", sha256=sha, defects=[],
                          scores=self.timed_scores())
            package = dict(video_sha256=sha, recommended_title="fixture", description="fixture", category_id="27",
                           video_tags=[], seo_quality_score=dict.fromkeys(seo_package.CRITERIA, 10))
            seo = folder / "short.seo.json"
            seo.write_text(json.dumps(package))
            sheet = dict(self.comedy(), QUALITY_SCORECARD=dict.fromkeys(studio.CRITERIA, 9),
                         narrator_slot="Charon", cinematic_shots=[self.wheel_shot() for _ in range(5)],
                         footage=[dict(source="cinematic.js:workshop:"+sha, license="own", sha256=sha) for _ in range(5)])
            del sheet["profile"]
            urls = [fact_short.OFFICIAL["kallanai"][1], "https://en.wikipedia.org/wiki/Kallanai_Dam"]
            sheet.update(topic="Kallanai", category="Engineering", sources=urls,
                         evidence=[dict(note=note, sources=[url]) for note, url in zip(
                             ("The dam crosses the river.", "A barrier spans the river."), urls)])
            lines = ["அணை எங்கே?", "ஆற்றின் குறுக்கே.", "அணையைப் பாருங்கள்.", "இங்கே பாருங்கள்.", "இதுதான் அணை."]
            sheet["hooks"][0] = lines[0]
            sheet["FINAL_APPROVED_SCRIPT"] = " ".join(lines)
            report["dialogue_id"] = ai.identity(render_review.spoken_tokens(sheet["FINAL_APPROVED_SCRIPT"]))
            (folder / "short.review.json").write_text(json.dumps(report))
            for scene, beat, line in zip(sheet["scenes"], fact_short.BEATS, lines, strict=True):
                scene.update(beat=beat, narration=line, evidence_ids=[0, 1], overlay_text="Dam")
            scores = sheet["QUALITY_SCORECARD"]
            sheet["editorial_review"] = dict(status="APPROVED", QUALITY_SCORECARD=scores, quality_report=dict(
                audience_quality.score(scores), content_id="fixture", scores=scores, fixes=[], unsupported_claims=[],
                decision="approved", factual_verification="passed", director=direction(5)["shots"], arc=investigation(),
                scene_key=audience_quality.scene_key(sheet["scenes"])))
            (folder / "short-production.json").write_text(json.dumps(sheet))
            return dict(**seo_package.upload_fields("short", package), sha256=sha,
                        seo_sha256=ai.file_digest(seo), sidecars=delivery.release_sidecars("short"))
        with patch.dict(os.environ, DRY_RUN="false"), patch("studio.check_encoding", return_value=42), patch.object(ai, "preflight") as probe, \
                patch.object(delivery, "validate"), patch("studio.validate_subtitles"), \
                patch.object(studio, "make_vertical", side_effect=build) as generate, \
                patch.object(delivery, "deliver") as send:
            digest = studio.prepare(journal, now, "first")
            restored = delivery.read(delivery.JOURNAL)
            cid = restored["studio_plan"]["short"]["content_id"]
            self.assertEqual(restored["content_history"][cid]["topic"], "Kallanai")
            self.assertEqual(restored["content_history"][cid]["quality_report"]["final_approval"], "verified")
            self.assertEqual(studio.prepare(restored, now, "second"), digest)
            probe.assert_called_once()
            generate.assert_called_once()
            with patch.object(account_check, "check") as accounts, self.assertRaises(WaitingForProvider):
                studio.publish(restored, digest, now=daily_cycle.scheduled_time("2027-01-01"))
            accounts.assert_not_called()
            send.assert_not_called()
            with patch.object(account_check, "check", return_value={"youtube": "invalid_grant"}), \
                    self.assertRaises(WaitingForProvider):
                studio.publish(restored, digest, now=now)
            send.assert_not_called()
            with patch.object(account_check, "check", return_value={"youtube": "verified"}):
                studio.publish(restored, digest, now=now)
            send.assert_called_once()
            (delivery.BUNDLE / "short.en.srt").write_text("tampered")
            with self.assertRaisesRegex(ValueError, "sidecar"):
                studio.publish(restored, digest)
            send.assert_called_once()
