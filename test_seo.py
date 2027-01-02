import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import seo_package as seo
from seo_performance import analyze
from trend_research import _parse_suggest_response


def fixture(role, series):
    d = seo._schema(role, series)
    d["hashtags"] = ["#SteamEngine", "#Engineering", "#தமிழ்"]
    concepts = [dict(seo.CONCEPT, text=f"Chamber {i}") for i in range(3)]
    d["thumbnail_concepts"] = concepts
    if role == "vertical":
        d.update(caption="மணி ஏன் நின்றது? ஒரு clue.", hashtags=["#TempleBell", "#தமிழ்", series["hashtag"]],
                 hashtag_roles=["topic", "audience", "series"])
    else:
        d.update(description="நீராவி எங்கே போகிறது? Follow the steam.", category_id="27",
                 titles=[dict(angle=a, title="Steam chamber " + a) for a in seo.ANGLES],
                 video_tags=["steam engine", "condenser", "நீராவி"])
        if role == "long":
            d["chapter_titles"] = ["The cylinder", "Steam moves", "The cold chamber"]
    return d


class SeoTests(unittest.TestCase):
    def test_more_short_tags_do_not_expand_reel_limit(self):
        tags = ["#Lighthouse", "#ஒளி", "#FresnelLens", "#தமிழ்", "#Navigation", "#Optics"]
        seo._validate(dict(fixture("short", None), hashtags=tags), "short", None, [])
        series = {"hashtag": "#ஒளி"}
        reel = dict(fixture("vertical", series), hashtags=tags, hashtag_roles=["topic"]*6)
        with self.assertRaisesRegex(ValueError, "number"):
            seo._validate(reel, "vertical", series, [])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            seo._validate(dict(fixture("short", None), hashtags=tags+["#OPTICS"]), "short", None, [])

    def test_real_frames_and_separate_packages_with_mocked_research_and_review(self):
        import subprocess
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "movie.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=128x96:rate=5",
                            "-t", "2", "-c:v", "libx264", str(video)], check=True)
            caps = root / "movie.ta.srt"
            caps.write_text("1\n00:00:00,100 --> 00:00:01,500\nதமிழ் steam")
            story = dict(series_id="bell-s1", series_title="Third Bell", part_number=2, part_title="Bell")
            for role in ("long", "short", "vertical"):
                prod = story if role == "vertical" else {"topic": {"topic": "Separate condenser", "sources": ["https://museum.example/fact"]}}
                series = seo._series(prod)
                report = dict(role=role, sha256=seo.digest(video), duration=2, status="APPROVED", scores={})
                copy = fixture(role, series)
                if role == "long":
                    copy["chapter_titles"] = []
                review = dict(scores=dict.fromkeys(seo.CRITERIA, 9), issues=[])
                with patch("seo_package._research", return_value=[]), patch("seo_package._generate_with_retry",
                     side_effect=[json.dumps(copy), json.dumps(review)]) as api:
                    result = seo.make_package(video, role, prod, report, caps,
                                              engine=SimpleNamespace(client=None, model_name="fixture", fallback_models=[]))
                self.assertEqual(len(api.call_args.args[2]), 3)
                self.assertEqual(result["video_sha256"], seo.digest(video))
                public = seo.upload_fields(role, result)
                if series:
                    self.assertIn("Part 2", public["instagram_caption"])
                    self.assertEqual(result["series"]["previous_episode"], 1)
                    self.assertNotIn("titles", result)
                else:
                    self.assertEqual(public["title"], copy["titles"][-1]["title"])
                    self.assertIn("https://museum.example/fact", public["description"])
                self.assertEqual(result["transcript"]["file"], caps.name)

    def test_malformed_draft_uses_existing_revision_and_still_requires_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vertical.mp4"
            path.write_bytes(b"fixture")
            caps = path.with_suffix(".ta.srt")
            caps.write_text("1\n00:00:00,000 --> 00:00:01,000\nதமிழ்")
            story = dict(series_id="bell-s1", series_title="Third Bell", part_number=1, part_title="Bell")
            report = dict(status="APPROVED", role="vertical", sha256=seo.digest(path), duration=2, scores={})
            draft = json.dumps(fixture("vertical", seo._series(story)))
            engine = SimpleNamespace(client=None, model_name="fixture", fallback_models=[])
            with patch("seo_package._research", return_value=[]), patch("subprocess.check_output", return_value=b"frame"), \
                    patch("seo_package._generate_with_retry", side_effect=["{", draft, "{}"]) as ask:
                with self.assertRaisesRegex(ValueError, "Malformed SEO review"):
                    seo.make_package(path, "vertical", story, report, caps, engine=engine)
                self.assertEqual([c.kwargs["route_kind"] for c in ask.call_args_list], ["seo", "seo", "seo_review"])

    def test_review_is_not_replaced_by_an_average_or_an_unchanged_revision(self):
        copy = fixture("short", None)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "short.mp4"
            path.write_bytes(b"bytes")
            srt = path.with_suffix(".ta.srt")
            srt.write_text("00:00:00 --> 00:00:01\nதமிழ்")
            low = dict.fromkeys(seo.CRITERIA, 10)
            low["metadata_accuracy"] = 8
            with patch("seo_package._research", return_value=[]), patch("subprocess.check_output", return_value=b"frame"), \
                    patch("seo_package._generate_with_retry", side_effect=[
                        json.dumps(copy), json.dumps(dict(scores=low, issues=[])), json.dumps(copy)]):
                with self.assertRaisesRegex(ValueError, "not revised"):
                    seo.make_package(path, "short", {"topic":"engine"}, dict(status="APPROVED", role="short",
                        sha256=seo.digest(path), scores={}, duration=1), srt,
                        engine=SimpleNamespace(client=None, model_name="fixture", fallback_models=[]))

    def test_verified_chapters_links_and_hashtag_limits(self):
        with self.assertRaisesRegex(ValueError, "timeline"):
            seo.chapter_starts({"FINAL_METADATA":{"chapters":[dict(section="late", start_seconds=420)]}}, 400)
        starts = seo.chapter_starts({"FINAL_METADATA":{"chapters":[dict(section=str(t), start_seconds=t)
                                    for t in (0, 5, 91, 220, 387)]}}, 390)
        draft = fixture("long", None)
        seo._validate(draft, "long", None, starts)
        self.assertIn("01:31 Steam moves", seo._public(draft.copy(), "long", None, starts, [])["description"])
        for change in ({"hashtags": ["#a", "#b", "#fyp"]}, {"description": "தமிழ் www.spam.com"},
                       {"hashtags": [f"#test{i}" for i in range(6)]}, {"chapter_titles": ["one"]}):
            with self.assertRaises(ValueError):
                seo._validate({**draft, **change}, "long", None, starts)

    def test_autocomplete_formats_and_comparable_performance(self):
        self.assertEqual(_parse_suggest_response('["a",["actual phrase"]]'), ["actual phrase"])
        self.assertEqual(_parse_suggest_response('f(["a",[["second phrase",0]]])'), ["second phrase"])
        row = dict(media_id="a", platform="YouTube", content_type="Short", category="science",
                   window_days=7, metrics=dict(impressions=2000, ctr_percent=2))
        peers = [dict(row, media_id=i, metrics=dict(impressions=1500, ctr_percent=4)) for i in ("b","c","d")]
        self.assertFalse(analyze(dict(row, window_days=2), peers)["recommendations"])
        self.assertEqual(analyze(row, [dict(p, content_type="documentary") for p in peers])["comparison_count"], 0)
        self.assertIn("thumbnail", analyze(row, peers)["recommendations"][0])
        row["metrics"] = {"opening_retention_percent": 40}
        for peer in peers:
            peer["metrics"] = {"opening_retention_percent": 80}
        self.assertIn("first clue", analyze(row, peers)["recommendations"][0])

    def test_reel_watch_comparison_accounts_for_running_time(self):
        row = dict(platform="Instagram", content_type="episodic Reel", category="Comedy", media_id="now",
                   window_days=7, duration=50, metrics={"avg_watch_seconds": 30})
        peers = [dict(row, duration=100, media_id=str(i), metrics={"avg_watch_seconds": 60}) for i in range(3)]
        self.assertEqual(analyze(row, peers)["recommendations"], [])
        longer = dict(row, duration=150, metrics={"avg_watch_seconds": 61})
        self.assertIn("first clue", analyze(longer, peers)["recommendations"][0])

    def test_changed_upload_copy_cannot_reuse_frozen_package(self):
        import daily_delivery as delivery
        with tempfile.TemporaryDirectory() as tmp, patch.object(delivery, "BUNDLE", Path(tmp)):
            video = Path(tmp) / "short.mp4"
            video.write_bytes(b"approved bytes")
            draft = seo._public(fixture("short", None), "short", None, [], [])
            draft["video_sha256"] = seo.digest(video)
            sidecar = video.with_suffix(".seo.json")
            sidecar.write_text(json.dumps(draft))
            item = dict(**seo.upload_fields("short", draft), sha256=seo.digest(video), seo_sha256=seo.digest(sidecar))
            plan = {"seo_version": 1, "short": item}
            self.assertEqual(delivery.approved_hash(plan, "short"), item["sha256"])
            item["title"] = "Unreviewed replacement"
            with self.assertRaisesRegex(ValueError, "copy does not match"):
                delivery.approved_hash(plan, "short")
            sidecar.write_text("{}")
            with self.assertRaisesRegex(ValueError, "package changed"):
                delivery.approved_hash(plan, "short")
