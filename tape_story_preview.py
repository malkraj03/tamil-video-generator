"""Render an independent Tamil fiction pilot without touching the publishing queue."""
import argparse
import wave

import numpy as np

import config
from animation_engine import render_animated_video
from tts_engine import TTSEngine


BEATS = [
    ("ஒரே ஒரு பாட்டு. மீரா சின்ன வயசுல தூங்குற வரைக்கும் அம்மா பாடுவாங்க. இன்னைக்கு அப்பாவோட ரேடியோ கடையை காலி செய்யும்போது, அந்தப் பாட்டு ஒரு பழைய கேசட்டில் கிடைச்சது.",
     "One lullaby. Her mother used to sing it till Meera fell asleep. Clearing out Dad's radio shop, she found it on a cassette."),
    ("Side A முடிஞ்சதும் எப்பவும் stop பண்ணிடுவா. இன்னைக்கு மட்டும் திருப்பிப் போட்டா. பின்னாடி அப்பாவோட கையெழுத்து. Take seventeen.",
     "She always stopped at the end of Side A. Today she turned it over. There was Dad's handwriting: Take seventeen."),
    ("முதல் வரியே சுருதி தப்பிச்சு. அப்பா சிரிச்சாரு. மறுபடியும் ஆரம்பிச்சாரு. அம்மா போன பிறகும் கதவுக்கு வெளியே கேட்ட அதே பாட்டு. இத்தனை நாளா, அது அப்பாவா?",
     "The first note was off. Dad laughed and started again. That song outside her door after Mum died. Had it been Dad all along?"),
]


def tape_sound(board, path):
    """A temporary sound-only edit: tape hiss, transport clicks and a lullaby motif."""
    rate = 48000
    t = np.arange(round(rate * board["duration"])) / rate
    rng = np.random.default_rng(17)
    hiss = rng.normal(0, .012, len(t))
    sound = hiss.copy()
    for i in (0, 2):
        beat = board["beats"][i]
        for n, note in enumerate([62, 65, 67, 65, 64, 62]):
            start = beat["start"] + (.65 if i == 0 else 1.4) + n * .7
            x = np.maximum(t - start, 0)
            env = (1 - np.exp(-x * 18)) * np.exp(-x * 2.9)
            hz = 440 * 2 ** ((note - 69 - (1 if i == 2 and n == 0 else 0)) / 12)
            phase = 2 * np.pi * hz * x + .12 * np.sin(28 * x)
            sound += .27 * env * (np.sin(phase) + .17 * np.sin(2 * phase))
    for beat in board["beats"]:
        x = t - beat["start"] - .2
        sound += 14 * hiss * (x >= 0) * np.exp(-np.maximum(0, x) * 75)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sound-study", action="store_true", help="Use original foley instead of speech for visual review")
    args = parser.parse_args()
    run_id = "side_b_sound_study" if args.sound_study else "side_b_story_pilot"
    if args.sound_study:
        duration = 26
        narration = config.AUDIO_DIR / f"{run_id}.wav"
    else:
        tts = TTSEngine(purpose="story")
        scenes = [{"section": "Story", "sentences": [ta]} for ta, _ in BEATS]
        takes = tts.generate_scene_audio(scenes, run_id)
        narration = tts.combine_audio(takes, run_id)
        duration = sum(t.clip_duration_s for t in takes)
    beats, words, cursor = [], sum(len(ta.split()) for ta, _ in BEATS), 0
    for i, (ta, en) in enumerate(BEATS):
        end = cursor + duration * len(ta.split()) / words
        beats.append(dict(start=cursor, end=end, narration=ta, english=en,
                          title="Side B", label=["THE SHOP", "THE HANDWRITING", "HIS VOICE"][i]))
        cursor = end
    beats[-1]["end"] = duration
    board = dict(kind="story", template_id="tape_shop", title="Side B", duration=duration,
                 brand="STORIES WITH AI", series_label="ORIGINAL SHORT FICTION", part_number=1, beats=beats)
    manifest = config.TEMP_DIR / f"{run_id}.json"
    if args.sound_study:
        tape_sound(board, narration)
    print(render_animated_video(board, narration, run_id, manifest, mood="cinematic"))


if __name__ == "__main__":
    main()
