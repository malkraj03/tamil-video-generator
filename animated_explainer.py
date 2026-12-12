"""Original refrigerator explainer prototype with deterministic 3D shots and narration."""
import argparse
import json

import config

BEATS = [
    {
        "title": "Cold inside.\nWhy hot outside?",
        "label": "A QUESTION HIDING IN YOUR KITCHEN",
        "narration": "Fridge உள்ளே குளிரா இருக்கு. ஆனா பின்னாடி ஏன் சூடா இருக்கு? அது ஒரு defect கிடையாது. Actually, fridge வேலை செய்றதுக்கான ஒரு clue! அது குளிரை புதுசா உருவாக்குற machine இல்ல. உள்ளே இருக்கிற heatஐ வெளியே கொண்டு போற machine. இந்த difference புரிஞ்சா, முழு mechanismமும் easy.",
        "english": "Cold inside, but warm at the back? That is a clue to how your fridge works. It moves heat from inside to outside. It does not simply create cold."
    },
    {
        "title": "First, pick up\nthe heat.",
        "label": "01 / EVAPORATOR",
        "narration": "உள்ளே இருக்கிற evaporatorல, low pressure refrigerant heatஐ எடுத்துக்கிட்டு evaporate ஆகுது. அதனால food compartment குளிருது. திரையில இருக்கிற blue flow, அந்த cooler part of the cycleஐ காட்டுது.",
        "english": "In the evaporator, low-pressure refrigerant absorbs heat and evaporates. This cools the food compartment. Blue marks the cooler part of this simplified cycle."
    },
    {
        "title": "Then, raise\nthe pressure.",
        "label": "02 / COMPRESSOR",
        "narration": "அடுத்தது compressor. அந்த refrigerant vapourஐ compress பண்ணும்போது pressureம் temperatureம் அதிகரிக்குது. இப்போ அது room airஐ விட சூடா இருக்கிறதால, heatஐ வெளியே விட முடியும்.",
        "english": "The compressor raises the refrigerant vapour's pressure and temperature. Now hotter than the room, it can release heat to the surrounding air."
    },
    {
        "title": "That heat has\nto go somewhere.",
        "label": "03 / CONDENSER",
        "narration": "Condenser அந்த heatஐ roomக்குக் கொடுக்குது. Refrigerant மீண்டும் liquidஆ மாறுது. அதனாலதான் பல fridgeகளோட பின்னாடியோ பக்கங்களிலோ warmth உணரலாம். Modelக்கு model coil இருக்கிற இடம் மாறும்.",
        "english": "The condenser releases heat into the room as refrigerant becomes liquid again. That explains the warm back or sides. The coil location varies between fridge models."
    },
    {
        "title": "One loop.\nA useful answer.",
        "label": "04 / EXPANSION → REPEAT",
        "narration": "Expansion device வழியா போகும்போது pressure குறையுது, cycle திரும்ப ஆரம்பிக்குது. சரி, doorஐ திறந்து வச்சா room குளிருமா? இல்லை! எடுத்த heat கூட compressor பயன்படுத்தின electrical energyயும் roomல heatஆ சேரும். அதனால ventilationக்கு manufacturer சொல்ற spaceஐ விடுங்க. Fridge பின்னாடி இருக்கிற சூடு இப்போ ஒரு mystery இல்ல!",
        "english": "The expansion device lowers pressure, and the cycle repeats. Can an open fridge cool a closed room? No. It releases the moved heat plus heat from its electrical input. Leave the airflow clearance recommended by its manufacturer."
    },
]


def storyboard(duration):
    total = sum(len(b["narration"].split()) for b in BEATS)
    cursor, beats = 0.0, []
    for beat in BEATS:
        end = cursor + duration * len(beat["narration"].split()) / total
        beats.append({**beat, "start": cursor, "end": end})
        cursor = end
    beats[-1]["end"] = duration
    return {
        "duration": duration, "beats": beats, "kind": "explainer",
        "title": "Why is a fridge warm at the back?",
        "asset_origin": "Original procedural geometry; no reference-reel assets reused.",
        "timing": "Approximate phrase timing within continuous narration.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--width", type=int, default=720)
    parser.add_argument("--height", type=int, default=1280)
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args()
    manifest = config.TEMP_DIR / "fridge_3d_storyboard.json"
    run_id = "fridge_3d_preview"
    duration = 75.0
    if not args.prepare_only:
        from tts_engine import TTSEngine
        tts = TTSEngine(category="Science Facts")
        text = " ".join(beat["narration"] for beat in BEATS)
        audios = tts.generate_scene_audio([{"section": "Hook", "sentences": [text]}], run_id)
        narration = tts.combine_audio(audios, run_id)
        duration = sum(a.clip_duration_s for a in audios)
    board = storyboard(duration)
    if not args.prepare_only:
        board["voice"] = tts.narration_profile.voice
        board["speech_model"] = tts._narrator.model
    manifest.write_text(json.dumps(board, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Storyboard: {manifest} ({duration:.1f}s)", flush=True)
    if args.prepare_only:
        return
    from animation_engine import render_animated_video
    output = render_animated_video(board, narration, run_id, manifest,
                                   args.width, args.height, args.fps)
    print(f"Preview ready (not published): {output}", flush=True)


if __name__ == "__main__":
    main()
