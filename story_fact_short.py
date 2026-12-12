"""Prepare Side B + its sourced science coda for Reels and Shorts. Never uploads."""
import argparse
import json
import subprocess

import config
from animation_engine import render_animated_video
from caption_engine import write_srt
from quality_control import master_video_audio
from tape_story_preview import tape_sound
from tts_engine import SentenceAudio, TTSEngine


SOURCES = [
    "https://americanhistory.si.edu/collections/object/nmah_1301358",
    "https://nationalmaglab.org/magnet-academy/watch-play/interactive-tutorials/tape-recorder/",
]
SCIENCE = [
    ("ஆனா ஒரு நிஜமான கேள்வி. அந்தச் சின்ன tape எப்படி ஒரு குரலை நினைவில் வைக்குது?",
     "The story was fiction. But how does a cassette remember a voice?"),
    ("Record பண்ணும்போது ஒலி ஒரு electrical signal ஆகுது. அந்த signal மாறும்போது record head உருவாக்குற காந்தப் புலமும் மாறுது. நகரும் tapeல ஒரு காந்தப் பதிவு உருவாகுது.",
     "Sound becomes an electrical signal. The recording head creates a changing magnetic field, leaving a pattern on the moving tape."),
    ("Playbackல அந்தப் பதிவு headஐ கடக்கும்போது மீண்டும் ஒரு signal கிடைக்குது. Amplifier, speaker வழியா அதை நாம குரலாகக் கேட்கிறோம்.",
     "During playback the moving magnetic pattern induces a signal in the head. An amplifier and speaker turn it back into sound."),
]


def write_combined_srt(output, boards):
    captions = [
        SentenceAudio(sentence=b["narration"], subtitle=b["english"], audio_path=output,
                      duration_s=b["end"]-b["start"], scene_idx=i, section=b["label"], gap_after_s=0)
        for board in boards for i, b in enumerate(board["beats"])
    ]
    write_srt(captions, output.with_suffix(".en.srt"), max_words=7)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sound-study", action="store_true")
    args = parser.parse_args()
    variant = "sound_study" if args.sound_study else "story_pilot"
    story = config.VIDEO_DIR / f"side_b_{variant}.mp4"
    if not story.exists():
        parser.error("Render the matching tape_story_preview.py variant first")
    key = f"side_b_{variant}_science"
    if args.sound_study:
        duration = 21
        narration = config.AUDIO_DIR / f"{key}.wav"
    else:
        tts = TTSEngine(category="Science Facts", expressive_voice="Sulafat")
        takes = tts.generate_scene_audio([dict(section="Science", sentences=[ta]) for ta, _ in SCIENCE], key)
        narration = tts.combine_audio(takes, key)
        duration = sum(t.clip_duration_s for t in takes)
    cursor, beats = 0, []
    total = sum(len(ta.split()) for ta, _ in SCIENCE)
    for i, (ta, en) in enumerate(SCIENCE):
        end = duration if i==2 else cursor+duration*len(ta.split())/total
        beats.append(dict(start=cursor,end=end,title="Inside the tape",label="FACT CHECK  /  SIMPLIFIED SIGNAL",
                          narration=ta,english=en))
        cursor = end
    board = dict(kind="explainer",template_id="magnetic_strip",brand="STORIES WITH AI",duration=duration,beats=beats)
    if args.sound_study:
        tape_sound(board, narration)
    fact = render_animated_video(board,narration,key,config.TEMP_DIR/f"{key}.json",mood="neutral")
    assemble(variant, story, fact, board)


def assemble(variant, story, fact, board):
    output = config.VIDEO_DIR / f"side_b_{variant}_reels_shorts.mp4"
    opening = json.loads((config.TEMP_DIR / f"side_b_{variant}.json").read_text(encoding="utf-8"))
    filters = (f"[0:a]atrim=duration={opening['duration']}[a0];"
               f"[1:a]atrim=duration={board['duration']}[a1];"
               "[0:v][a0][1:v][a1]concat=n=2:v=1:a=1[v][mix];"
               "[mix]alimiter=limit=0.65:level=0:latency=1[a]")
    subprocess.run(["ffmpeg","-y","-v","error","-i",str(story),"-i",str(fact),
                    "-filter_complex",filters,
                    "-map","[v]","-map","[a]","-c:v","libx264","-crf","18","-preset","fast",
                    "-c:a","aac","-b:a","192k","-movflags","+faststart",str(output)],check=True)
    master_video_audio(output)
    write_combined_srt(output, (opening, board))
    title = "Side B | ஒரு கேசட் எப்படி குரலை நினைவில் வைக்கும்?"
    description = ("மீராவின் கதை கற்பனை. Tape recording பற்றிய விளக்கம் உண்மை.\n"
                   "Meera's story is fiction. The magnetic recording explanation is factual.\n\nSources:\n"
                   + "\n".join(SOURCES))
    metadata = dict(video=str(output),preview_only=variant=="sound_study",
                    instagram=dict(caption=title+"\n"+description),
                    youtube_shorts=dict(title=title,description=description))
    output.with_suffix(".json").write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
