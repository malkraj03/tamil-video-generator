"""Animated character-story prototype for the reviewed Kamala/Kadhir opening episode."""
import argparse
import hashlib
import json
from pathlib import Path

import config
from animation_engine import render_animated_video
from instagram_reel_engine import _episode_to_tts_scenes
from tts_engine import TTSEngine

EPISODE_SIGNATURE = "8fd3485f22c553a22f608e28babd602ccf3b0460f9c8719808ebfe9e1a65506c"
TITLES = [
    "One meal.\nOne big dream.", "Building\na way out.", "A tiny chip.\nA big hope.",
    "A mother's\nquiet faith.", "Then came\nthe message.", "₹50,000.\n24 hours.",
    "His invention.\nOr his education?",
]
ENGLISH = [
    "That fire you feel when hunger bites can burn down the world. By the roadside, Kamala struggled to sell idlis in a torn sari.",
    "Beside her, her son Kadhir worked on broken electronics with grease-stained hands. He wasn't just a mechanic. He had a gift for electronic circuits.",
    "Using scrap from a junk shop, he had built a smart battery controller. Mom, this little chip is going to change our lives!",
    "Kamala gently placed a pottu on his forehead and fed him warm idlis. You will succeed, son. For a moment, their poverty faded away.",
    "Then came a cruel test: an urgent college message. Unless he paid his semester fees by tomorrow, Kadhir would be expelled.",
    "They needed fifty thousand rupees. His mother opened her savings tin. There wasn't even a hundred. Only twenty-four hours remained to pay, and there was barely enough food at home.",
    "Will Kadhir pawn his dream invention, or give up college? Follow to watch the next part.",
]


def storyboard(episode, duration):
    text = " ".join(scene["narration"].strip() for scene in episode["scenes"])
    if hashlib.sha256(text.encode()).hexdigest() != EPISODE_SIGNATURE:
        raise ValueError("This directed scene plan supports the reviewed first episode only")
    total = len(text.split())
    cursor, beats = 0.0, []
    for i, scene in enumerate(episode["scenes"]):
        end = cursor + duration * len(scene["narration"].split()) / total
        beats.append({
            "title": TITLES[i], "label": f"PART 1 / {i + 1:02d}",
            "narration": scene["narration"], "english": ENGLISH[i],
            "start": cursor, "end": end,
        })
        cursor = end
    beats[-1]["end"] = duration
    return {
        "kind": "story", "template_id": "kamala_kadhir_part1",
        "title": "Her Torn Sari. His Big Dream.",
        "brand": "STORIES WITH AI", "series_label": "A MOTHER'S FAITH",
        "series_id": episode["series_id"], "part_number": episode["part_number"],
        "duration": duration, "beats": beats,
        "asset_origin": "Original procedural characters, environment, props and gestures.",
        "timing": "Approximate beat timing; narrated acting, not phoneme lip sync.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episode-manifest", type=Path, required=True)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args()
    episode = json.loads(args.episode_manifest.read_text(encoding="utf-8"))["episode"]
    board = storyboard(episode, 84.48)
    manifest = config.TEMP_DIR / "story_3d_storyboard.json"
    run_id = "story_3d_preview"
    if not args.prepare_only:
        tts = TTSEngine(purpose="story")
        audios = tts.generate_scene_audio(_episode_to_tts_scenes(episode), run_id)
        narration = tts.combine_audio(audios, run_id)
        duration = sum(a.clip_duration_s for a in audios)
        if not 60 <= duration <= 120:
            raise ValueError("Story narration must be 60–120 seconds")
        board = storyboard(episode, duration)
        board["voice"], board["speech_model"] = tts.narration_profile.voice, tts._narrator.model
    manifest.write_text(json.dumps(board, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Story storyboard: {manifest}", flush=True)
    if args.prepare_only:
        return
    output = render_animated_video(board, narration, run_id, manifest,
                                   args.width, args.height, args.fps, mood="cinematic")
    print(f"Story preview ready (not published): {output}", flush=True)


if __name__ == "__main__":
    main()
