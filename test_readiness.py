"""Offline scheduled-worker rehearsal: no provider access or publication."""
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

import daily_cycle as cycle
import daily_delivery as delivery
import first_season
import pilot_motion
import production_budget as budget
import science_motion
import shorts_engine as vertical
import vertical_motion as motion
from caption_engine import TranscriptMismatch, transcribe_voice
from seo_performance import creative_hint
from render_review import DIMENSIONS, check_scene_motion, digest, validate_subtitles
from tts_engine import HookTimingError, SentenceAudio, TTSEngine
from visual_engine import footage_manifest


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("model_routing.STATE_DIR", self.root))
        self.enterContext(patch.dict(os.environ, ENABLE_INSTAGRAM_REELS="true",
            ENABLE_YOUTUBE_SHORTS="true", ENABLE_YOUTUBE_LONG_VIDEO="true",
            PRODUCTION_PHASE="PHASE_1", CONTENT_MODE="SHORT_FORM_ONLY"))

    def test_all_platforms_alternate_across_restart_and_failed_documentary(self):
        journal = {}
        first_film = None
        for day, slot in (("2026-12-29", "A"), ("2026-12-31", "B"),
                          ("2027-01-02", "B"), ("2027-01-04", "A"), ("2027-01-06", "B")):
            journal = json.loads(json.dumps(journal))
            self.assertEqual(cycle.claim(journal, day, day), "new")
            current = journal["cycle"]
            self.assertEqual(current["destinations"], cycle.BUNDLES[slot])
            self.assertEqual(cycle.claim(journal, day, "duplicate"), "done")
            if day == "2026-12-31":
                first_film = current["cycle_id"]
                current["production_status"] = "WAITING_FOR_QUOTA"
                self.assertEqual(cycle.claim(journal, "2027-01-01", "early"), "done")
                continue
            if day == "2027-01-02":
                self.assertEqual(first_film, current["cycle_id"])
            cycle.complete(journal, dict(destinations=current["destinations"],
                receipts={d: {"id": d + day} for d in current["destinations"]}))
        self.assertEqual(journal["cycle"]["cycle_index"], 3)

    def test_preflight_checks_identity_and_footage_without_admission(self):
        obs = dict(project_id="stage-project", environment="staging", source="Google AI Studio",
                   dedicated_project=True, billing="unbilled", no_paid_overages=True,
                   key_sha256=hashlib.sha256(b"fixture").hexdigest(),
                   verified_at=datetime.now(timezone.utc).isoformat(),
                   models={m: dict(free=True, rpm=3, rpd=20, remaining=20, tpm=10000, max_input_tokens=9000)
                           for m in budget.COSTS["youtube"]})
        with patch.dict(os.environ, DRY_RUN="true", GITHUB_ACTIONS="true", FREE_TIER_ONLY="true",
                        COST_MODE="ZERO_BUDGET", GEMINI_API_KEY="fixture", TTS_PROVIDER="gemini",
                        GEMINI_TTS_MODEL=budget.VOICE, GEMINI_PROJECT_ID="stage-project",
                        PRODUCTION_GEMINI_PROJECT_ID="stage-project", ZERO_BUDGET_SNAPSHOT=json.dumps(obs)), \
                patch("instagram_story_engine.InstagramStoryEngine") as engine, \
                patch("visual_engine.require_motion_source") as motion:
            with self.assertRaisesRegex(budget.BudgetHold, "separate"):
                budget.staging_preflight()
            os.environ["PRODUCTION_GEMINI_PROJECT_ID"] = "production-project"
            engine.return_value.load_state.return_value = {}
            with redirect_stdout(StringIO()), patch.dict(os.environ, GITHUB_OUTPUT=str(self.root/"probe")):
                budget.staging_preflight()
            self.assertEqual((self.root/"probe").read_text().strip(), "probe_reel=true")
            motion.assert_called_once()
            engine.return_value.load_state.return_value = dict(first_season.outline(), series_id="third-bell-s1",
                next_part_index=0, pending_episode={"part_number": 1}, published=[])
            with patch.dict(os.environ, STAGING_CAMPAIGN="true", GITHUB_OUTPUT=str(self.root/"pilot-probe")), \
                    redirect_stdout(StringIO()):
                budget.staging_preflight()
            self.assertEqual((self.root/"pilot-probe").read_text().strip(), "probe_reel=true")
            with patch.dict(os.environ, STAGING_CAMPAIGN="true", STAGING_PILOT_DRAFT="{}",
                            GITHUB_SHA="b"*40, REVIEWED_PILOT_SHA256="b"*64), \
                    self.assertRaisesRegex(budget.BudgetHold, "draft schema"):
                budget.staging_preflight()
            self.assertFalse((self.root/"budget-staging.json").exists())
            engine.return_value.load_state.return_value = {"pending_episode": {"part_number": 1}, "next_part_index": 0}
            with patch.dict(os.environ, GITHUB_ENV=str(self.root/"env")), redirect_stdout(StringIO()):
                budget.staging_preflight()
            self.assertEqual((self.root/"env").read_text().strip(), "STAGING_HELD_FORMATS=instagram")
            motion.side_effect = ValueError("No footage")
            with self.assertRaisesRegex(ValueError, "footage"):
                budget.staging_preflight()
            self.assertFalse((self.root/"budget-staging.json").exists())

    def test_unstaged_revision_does_not_take_a_live_slot(self):
        now = cycle.scheduled_time("2027-01-15")
        with patch.dict(os.environ, DRY_RUN="false", GITHUB_SHA="unvalidated", GITHUB_RUN_ID="42",
                        GITHUB_OUTPUT=str(self.root/"out"), RUN_CREATED_AT=now.isoformat(),
                        ENABLE_YOUTUBE_LONG_VIDEO="false", AUTOMATION_STATE_GIT=""), \
                patch.object(cycle, "STATE_DIR", self.root), patch.object(sys, "argv", ["cycle","plan"]), \
                patch.object(cycle, "datetime", wraps=datetime) as dt:
            dt.now.return_value = now
            with self.assertRaisesRegex(budget.BudgetHold, "Production blocked"):
                cycle.cli()
            self.assertFalse((self.root/"delivery.json").exists())

    def test_dry_prepare_partial_staging_and_sidecar_integrity(self):
        bundle = self.root/"delivery"
        source = self.root/"source.mp4"
        source.write_bytes(b"isolated motion fixture")
        for lang, text in (("ta", "எப்படி?"), ("en", "How?")):
            source.with_suffix(f".{lang}.srt").write_text(f"1\n00:00:00,200 --> 00:00:01,500\n{text}\n")
        report = dict(role="short", status="APPROVED", duration=36, sha256=digest(source), defects=[],
                      scores={k:dict(score=9, observation="fixture") for k in DIMENSIONS})
        package = dict(video_sha256=digest(source), opening_line="How?", recommended_title="How?",
                       description="Example", video_tags=["science"], category_id="27")
        def reject():
            (bundle/"vertical.mp4").write_bytes(b"rejected")
            (bundle/"vertical.rejected.json").write_text("{}")
            raise ValueError("Rejected export")
        with patch.dict(os.environ, DRY_RUN="true", RESERVED_FORMATS="instagram,shorts",
                        FREE_TIER_ONLY="true", AUTOMATION_STATE_GIT="", QUOTA_STATE_GIT="",
                        GITHUB_RUN_ID="1", GITHUB_SHA="test", DELIVERY_ARTIFACT="fixture",
                        BUDGET_WORKER_ID="", ENABLE_YOUTUBE_LONG_VIDEO="false", GITHUB_STEP_SUMMARY=""), \
                patch.object(delivery, "BUNDLE", bundle), patch.object(delivery, "JOURNAL", self.root/"journal"), \
                patch.object(delivery, "story", side_effect=reject), \
                patch.object(delivery, "validate_subtitles"), \
                patch("fact_short.produce", return_value=(source, dict(part_title="test", caption="test",
                      thumbnail_text="How?", hashtags=[]))), patch.object(delivery, "validate"), \
                patch.object(delivery, "video_covers", side_effect=lambda v,h,p,l: p.write_bytes(b"cover")), \
                patch.object(delivery, "review_export", return_value=report), \
                patch.object(delivery, "make_package", return_value=package), patch.object(delivery, "send_reel") as ig, \
                patch.object(delivery, "YouTubeUploader") as yt:
            with budget.ledger() as state:
                state["campaigns"] = {"test":dict(worker="fixture", selected=["instagram","shorts"])}
                state["jobs"] = {"fixture:"+d:dict(status="RESERVED") for d in ("instagram","shorts")}
            delivery.prepare("2027-01-15", {}, "1920x1080")
            self.assertFalse((bundle/"vertical.mp4").exists())
            self.assertTrue((bundle/"vertical.rejected.json").exists())
            with self.assertRaisesRegex(RuntimeError, "Partial staging"), redirect_stdout(StringIO()):
                budget.staging_checkpoint("validated")
            with budget.ledger() as state:
                self.assertEqual(set(state["campaigns"]["test"]["approved"]), {"shorts"})
            self.assertFalse((self.root/"staging-validation.json").exists())
            plan = delivery.read(bundle/"plan.json")
            self.assertEqual(delivery.approved_hash(plan, "short"), digest(source))
            (bundle/"short.cover.jpg").write_bytes(b"wrong image")
            with self.assertRaisesRegex(ValueError, "cover"):
                delivery.approved_hash(plan, "short")
            (bundle/"short.cover.jpg").write_bytes(b"cover")
            (bundle/"short.en.srt").write_text("replaced")
            with self.assertRaisesRegex(ValueError, "sidecar"):
                delivery.approved_hash(plan, "short")
            ig.assert_not_called()
            yt.assert_not_called()

    def test_dry_run_rejects_direct_delivery(self):
        with patch.dict(os.environ, GITHUB_ACTIONS="true", DRY_RUN="true"), \
                self.assertRaisesRegex(budget.BudgetHold, "Dry run"):
            delivery.deliver({}, {}, "test", "run", ["shorts"])

    def test_bilingual_timeline_matches_final_streams(self):
        path = self.root/"vertical.mp4"
        ta, en = path.with_suffix(".ta.srt"), path.with_suffix(".en.srt")
        cue = "1\n00:00:00,200 --> 00:00:03,500\n"
        ta.write_text(cue+"எப்படி?")
        en.write_text(cue+"How?")
        with patch("render_review.streams", return_value=({"duration":4}, {"duration":4})):
            validate_subtitles(path)
            validate_subtitles(path, [{"narration": "எப்படி?"}])
            with self.assertRaisesRegex(ValueError, "approved scene"):
                validate_subtitles(path, [{"narration": "எப்படி இல்லை?"}])
            for broken in ("", cue.replace("03,500", "03,000")+"How?", cue+"எப்படி?",
                           cue.replace("03,500", "05,000")+"How?", cue+"How?\n\n"+cue+"Again"):
                en.write_text(broken)
                with self.assertRaises(ValueError):
                    validate_subtitles(path)
        en.write_text(cue+"How?")
        with patch("render_review.streams", return_value=({"duration":12}, {"duration":12})), \
                self.assertRaisesRegex(ValueError, "final speech"):
            validate_subtitles(path)

    def test_decoded_master_rejects_black_and_frozen_picture(self):
        path = self.root/"long.mp4"
        path.with_suffix(".en.srt").write_text("00:00:00,000 --> 00:00:05,000")
        for color in ("black", "red"):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                            f"color={color}:s=320x180:r=24:d=5", "-f", "lavfi", "-i",
                            "sine=frequency=440:duration=5", "-c:v", "libx264", "-c:a", "aac", str(path)],
                           check=True)
            with self.assertRaisesRegex(ValueError, "black or frozen"):
                delivery.validate(path, False)

    def test_voice_gap_is_detected_before_recognition(self):
        path = self.root/"silent.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "anullsrc=r=24000:cl=mono", "-t", "6", str(path)], check=True)
        engine = Mock()
        with self.assertRaisesRegex(TranscriptMismatch, "silence"):
            transcribe_voice([SentenceAudio("Missing", path, 6, 0, "Story")], engine=engine)
        engine.client.models.generate_content.assert_not_called()

    def test_motion_manifest_rejects_relabelled_bytes_and_missing_credit(self):
        paths = [self.root/"a.mp4", self.root/"b.mp4"]
        for path in paths:
            path.write_bytes(b"same shot")
            path.with_suffix(".json").write_text(json.dumps(dict(source=path.name, license="Owned")))
        with self.assertRaisesRegex(ValueError, "Repeated"):
            footage_manifest(paths)
        paths[1].write_bytes(b"new shot")
        self.assertEqual(footage_manifest(paths)[1]["sha256"], digest(paths[1]))
        paths[1].with_suffix(".json").write_text('{"source":"placeholder"}')
        with self.assertRaisesRegex(ValueError, "provenance"):
            footage_manifest(paths)

    def test_daily_rotation_after_explicit_phase_change(self):
        for phase in ("PHASE_2", "PHASE_3"):
            os.environ["PRODUCTION_PHASE"] = phase
            journal = {}
            for date, slot in enumerate("ABAB", 1):
                day = f"2027-02-{date:02}"
                self.assertEqual(cycle.claim(journal, day, day), "new")
                self.assertEqual(journal["cycle"]["current_slot"], slot)
                cycle.complete(journal, dict(destinations=cycle.BUNDLES[slot],
                    receipts={dest: {"id": day+dest} for dest in cycle.BUNDLES[slot]}))
                journal = json.loads(json.dumps(journal))

    def test_directed_clues_are_distinct_moving_and_pilot_only(self):
        original = dict(first_season.pilot(), series_id="third-bell-s1")
        pilot = pilot_motion.direct(original)
        self.assertTrue(pilot_motion.matches(pilot))
        self.assertFalse(pilot_motion.matches(dict(pilot, part_number=2)))
        self.assertFalse(pilot_motion.matches(dict(pilot, series_id="other")))
        self.assertEqual([s["narration"] for s in original["scenes"]], [s["narration"] for s in pilot["scenes"]])
        pilot["scenes"][0]["visual_query"] = "different scene"
        self.assertFalse(pilot_motion.matches(pilot))
        frames = set()
        for shot in pilot_motion.SHOTS:
            a = pilot_motion.frame(shot, 0).resize((90,160)).tobytes()
            self.assertNotEqual(a, pilot_motion.frame(shot, 1).resize((90,160)).tobytes())
            frames.add(a)
        self.assertEqual(len(frames), 6)

    def test_animation_respects_script_cast_and_location(self):
        episode = pilot_motion.direct(dict(first_season.pilot(), series_id="third-bell-s1"))
        plan = motion.character_plan(episode)
        self.assertEqual(sum(map(len, plan)), 22)
        motion.preflight(plan)
        episode["scenes"][-1]["narration"] = "A different ending"
        self.assertIsNone(motion.character_plan(episode))
        episode.update(part_number=2, series_bible=first_season.BIBLE)
        scene = episode["scenes"][0]
        scene.update(portrait_of="Meena", characters=["Meena"], speaker="Meena",
                     location="inside the cinema", emotion="surprise")
        plan = motion.character_plan(episode)
        self.assertTrue(plan[0][0][0]["speaking"])
        self.assertTrue(plan[0][0][0]["startled"])
        self.assertIsNone(plan[1][0][0])
        scene["location"] = "a beach"
        self.assertIsNone(motion.character_plan(episode))
        scene.update(location="cinema", characters=["Ravi"])
        self.assertIsNone(motion.character_plan(episode))

    def test_lunar_marker_points_to_earth_only_when_locked_throughout_orbit(self):
        for step in range(37):
            x, y, angle = science_motion.orbit_pose(step / 36)
            radians = math.radians(angle)
            # Project the local left-facing marker onto the direction to Earth.
            self.assertAlmostEqual((x*math.cos(radians)+y*math.sin(radians))/math.hypot(x,y), 1)
        x, _, angle = science_motion.orbit_pose(.5, synchronous=False)
        self.assertLess(x*math.cos(math.radians(angle)), 0)

    def test_lunar_diagram_needs_explicit_direction_and_cited_evidence(self):
        scene = dict(visual_query="moon synchronous rotation", visual_style="diagram",
                     narration="நிலவு", evidence_ids=[0])
        episode = dict(scenes=[scene, dict(scene, visual_query="night sky")],
                       evidence=[dict(note="The Moon has craters."),
                                 dict(note="The Moon is in synchronous rotation with Earth.")])
        self.assertIsNone(science_motion.lunar_plan(episode))
        scene["evidence_ids"] = [1]
        plan = science_motion.lunar_plan(episode)
        self.assertIsNone(plan[1][0][0])
        motion.preflight([plan[0]])
        scene["visual_style"] = "real footage"
        self.assertIsNone(science_motion.lunar_plan(episode))

    def test_directed_props_reuse_design_and_follow_their_grip(self):
        actor = dict(name="Selvi", art="farmer", poses=[[150,520,1,0]]*2)
        pot = dict(name="held:pot", art="E B35633 0 -40 41 40;E 8C3927 0 -77 29 7",
                   poses=[[230,387,1,0],[238,345,1,6],[239,308,1,15]])
        scene = dict(narration="ஒரு பானை", motion=dict(set="courtyard", move="locked", layers=[actor,pot]))
        after = dict(scene, motion=dict(scene["motion"], layers=[
            dict(actor, art="reuse"), dict(pot, art="reuse", poses=pot["poses"][::-1])]))
        plan = motion.directed_plan([scene, after])
        self.assertEqual(plan[1][0][0]["layers"][1]["art"], pot["art"])
        after["motion"]["layers"][1]["art"] = "E 888888 0 0 48 34"
        with self.assertRaisesRegex(ValueError, "changed recurring"):
            motion.directed_plan([scene, after])
        pot["poses"][-1][0] = 410
        with self.assertRaisesRegex(ValueError, "out of reach"):
            motion.directed_plan([scene])

    def test_animated_dialogue_only_moves_the_current_speakers_mouth(self):
        layers = [dict(name="owner", art="shopkeeper", poses=[[145, 360, .5, 0], [172, 390, .5, 6]]),
                  dict(name="ghost", art="night_spirit", poses=[[392, 345, .5, 0], [359, 322, .5, -3]])]
        scene = dict(narration="டீ போடட்டுமா?", speaker="lead",
                     motion=dict(set="tea_stall", move="locked", layers=layers))
        for speaker, levels in (("lead", [.8, 0]), ("visitor", [0, .8])):
            shot = motion.directed_plan([dict(scene, speaker=speaker)])[0][0][0]
            surface = motion.sk.Surface(108, 192)
            with patch("illustration.tea_stage.actor") as actor:
                motion.pose(motion.Art(surface.getCanvas()), shot, .2, .5, 5, .8)
            self.assertEqual([call.args[3] for call in actor.call_args_list], levels)
        with self.assertRaisesRegex(ValueError, "fictional speaker"):
            motion.directed_plan([dict(scene, speaker=None)])

    def test_vertical_direction_rejects_stock_only_camera_only_and_hidden_motion(self):
        with self.assertRaisesRegex(ValueError, "no stock"):
            motion.directed_plan([dict(narration="கதை",visual_query="walking")])
        actor = dict(name="lead",art="farmer",poses=[[132,525,1,0]]*2)
        prop = dict(name="ball",art="E FFC341 0 0 41 41", poses=[[240,389,1,0]]*2)
        scene = dict(narration="கதை",motion=dict(set="night",move="push",layers=[actor,prop]))
        with self.assertRaisesRegex(ValueError,"only camera"):
            motion.directed_plan([scene])
        prop["poses"] = [[200,780,1,0],[410,780,1,15]]
        with self.assertRaisesRegex(ValueError,"visible action"):
            motion.directed_plan([scene])
        prop["poses"] = [[220,315,1,0],[395,443,1,0]]
        with self.assertRaisesRegex(ValueError, "Repeated"):
            motion.directed_plan([scene, dict(scene,motion=dict(scene["motion"],move="tilt"))])

    def test_visual_cuts_follow_the_recording_instead_of_word_count(self):
        plan = [[("hook", "one two")], [("payoff", "three four")]]
        audio = SentenceAudio("one two three four", self.root/"voice.wav", 7, 0, "Explanation",
                              gap_after_s=.3, shot_weights=((0, 2), (1, 2)),
                              spoken_cues=[dict(text="one", start=0, end=.4),
                                           dict(text="two three", start=.4, end=2),
                                           dict(text="four", start=2, end=7)])
        motion.align(audio, plan)
        self.assertAlmostEqual(audio.visual_shots[0][1], 1.2)
        self.assertAlmostEqual(sum(duration for _, duration in audio.visual_shots), 7.3)
        audio.spoken_cues[-1]["text"] = "five"
        with self.assertRaisesRegex(ValueError, "verified speech"):
            motion.align(audio, plan)

    def test_character_animation_encodes_moving_credited_footage(self):
        source = self.root/"voice.wav"
        with source.open("wb") as stream:
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "sine=frequency=440:duration=2", "-f", "wav", "-"], stdout=stream, check=True)
        audio = SentenceAudio("மீனா", source, 2, 0, "Story", gap_after_s=0,
                              spoken_cues=[dict(text="மீனா", start=0, end=2)])
        cuts = motion.align(audio, [[("question", "மீனா")]])
        videos = motion.render(self.root, [audio], [cuts])
        self.assertEqual(footage_manifest(videos)[0]["source"], "film_art.py:question")
        check_scene_motion(videos[0], [dict(start_seconds=0, rendered_duration_seconds=2)])
        with vertical.VideoFileClip(str(videos[0]), audio=False) as clip:
            self.assertEqual(tuple(clip.size), (1080, 1920))
            self.assertFalse((clip.get_frame(.1) == clip.get_frame(1.7)).all())

    def test_finished_motion_excludes_changing_captions(self):
        path = self.root/"caption-only.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=270x480:rate=30:duration=2,drawbox=x=0:y=0:w=270:h=290:color=white:t=fill",
                        "-c:v", "libx264", str(path)], check=True)
        with self.assertRaisesRegex(ValueError, "visible motion"):
            check_scene_motion(path, [dict(start_seconds=0, rendered_duration_seconds=2)])

    def test_hook_fails_before_body_synthesis(self):
        tts = TTSEngine.__new__(TTSEngine)
        tts._narrator = Mock(purpose="short")
        tts.output_dir = self.root
        with patch.object(tts, "_duration", return_value=2.5), self.assertRaises(HookTimingError):
            tts._generate_natural_audio([{"section":"Hook", "sentences":["Question?"]},
                                         {"section":"Explanation", "sentences":["Body."]}], "test")
        tts._narrator.synthesize.assert_called_once()

    def test_feedback_only_for_comparable_completed_windows(self):
        current = dict(platform="Instagram", content_type="episodic Reel", category="mystery",
                       media_id="new", window_days=7, metrics={"avg_watch_seconds":10})
        history = [dict(current, media_id=i, metrics={"avg_watch_seconds":30}) for i in range(1, 4)]
        with patch.dict(os.environ, PERFORMANCE_SNAPSHOT=json.dumps(dict(current=current, history=history))):
            self.assertIn("first clue", creative_hint("Instagram", "episodic Reel", "mystery"))
            self.assertFalse(creative_hint("Instagram", "episodic Reel", "horror"))
            os.environ["PERFORMANCE_SNAPSHOT"] = json.dumps(dict(current=current, history=history[:2]))
            self.assertFalse(creative_hint("Instagram", "episodic Reel", "mystery"))

    def test_real_vertical_composite_keeps_cues_and_cards_off_picture(self):
        path = self.root/"motion.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=white:size=270x480:rate=24:duration=2", "-c:v", "libx264", str(path)], check=True)
        audio = SentenceAudio("எப்படி?", path, 2, 0, "Hook", gap_after_s=0,
                              spoken_cues=[dict(start=.2, end=1.5, text="எப்படி?", en="How?")])
        with patch.object(vertical, "TEMP_DIR", self.root):
            clip = vertical._vertical_narration_clip([path], audio, vertical._THEMES[0], 1080, 1920,
                                                    scenes=[dict(beat="hook", overlay_text="எப்படி?")], synchronized=[0])
            try:
                self.assertEqual(clip.duration, 2)
                for t in (0, 1, 1.8):
                    frame = clip.get_frame(t)
                    self.assertEqual(frame.shape, (1920, 1080, 3))
                    self.assertGreater(frame.min(), 245)
            finally:
                clip.close()
