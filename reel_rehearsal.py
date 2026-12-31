"""Private timing and acting rehearsal. Never enters the delivery bundle."""
import argparse
import json
import os
import subprocess
from fractions import Fraction
from pathlib import Path

import first_season
from ada_trial import TamilVoice, summarize
from daily_delivery import validate
from motion_preview import render
from reference_trial import calibrate
from render_review import check_encoding, check_scene_motion, digest, streams, validate_subtitles


ENGLISH = {
    "ring": "A bell rang.",
    "blackout": "Meena cut the power. The theatre went dark.",
    "echo": "In the darkness, the bell rang again.",
    "ravi": "Uncle Ravi didn't even look back.",
    "balcony": "One chair stood alone in the balcony.",
    "memory": "It was Amma's usual seat.",
    "question": "Uncle, is anyone else in here?",
    "silence": "No reply.",
    "answer": "Uncle Ravi said, \"Meena, check your watch.\"",
    "watch": "It was exactly intermission time.",
    "third": "The third bell.",
    "down": "This time Meena didn't look up.",
    "spill": "A line moved through the spilled tea.",
    "cord": "It was a thin cotton cord.",
    "realize": "Pull this cord and the bell rings.",
    "who": "But who's pulling it?",
    "grille": "The cord ran under the ticket counter grille.",
    "tug": "Someone pulled from the other side.",
    "resist": "Meena held on.",
    "knot": "A knot caught between her fingers.",
    "eyes": "For the first time, Uncle Ravi met her eyes.",
    "warning": "Meena, don't untie that knot.",
}


def timestamp(seconds):
    ms = round(seconds * 1000)
    return f"00:{ms//60000:02}:{ms//1000%60:02},{ms%1000:03}"


def inspect_preview(path, timeline):
    if [s[0] for s in timeline] != list(ENGLISH):
        raise ValueError("English cue order differs from pilot")
    for lang in ("ta", "en"):
        cues = [f"{i}\n{timestamp(start)} --> {timestamp(end)}\n{line if lang == 'ta' else ENGLISH[shot]}\n"
                for i, (shot, start, end, line) in enumerate(timeline, 1)]
        path.with_suffix(f".{lang}.srt").write_text("\n".join(cues), encoding="utf-8")
    duration = check_encoding(path, "vertical")
    video, _ = streams(path)
    if Fraction(video["avg_frame_rate"]) != 30 or abs(duration - timeline[-1][2]) > .04:
        raise ValueError("Unexpected frame rate or picture length")
    validate_subtitles(path, first_season.pilot()["scenes"], story=True)
    validate(path, True)
    # The first picture begins under the 180 ms sound lead-in, before cue one.
    cuts = [0.0] + [end for _, _, end, _ in timeline]
    check_scene_motion(path, [dict(start_seconds=start, rendered_duration_seconds=end-start)
                              for start, end in zip(cuts, cuts[1:])])
    report = dict(release_eligible=False, kind="timing-only", duration=duration, shots=len(timeline),
                  sha256=digest(path), captions="line-timed, not ASR verified")
    path.with_suffix(".json").write_text(json.dumps(report, indent=2))
    print(f"::notice::Preview only: {len(timeline)} shots, {duration:.2f}s; no release")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--ada", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    args.folder.mkdir(mode=0o700)
    narrator = None
    if args.ada:
        calibration = calibrate(args.ada.parent / "data/ta_in")
        narrator = TamilVoice(args.ada, args.folder)
    elif os.getenv("GITHUB_ACTIONS"):
        raise SystemExit("Cloud rehearsal requires a pinned narrator")
    path, timeline = render(preview=args.folder, narrator=narrator)
    if narrator:
        report = dict(release_eligible=False, calibration=calibration, attempts=narrator.results,
                      held=narrator.holds, count=narrator.count)
        report.update(summarize(narrator.results))
        for label in ("initial", "last_attempt", "final"):
            print(f"::notice::ADA {label}: {json.dumps(report[label])}", flush=True)
        (args.folder / "speech.json").write_text(json.dumps(report))
        print(f"::notice::ADA: {narrator.count} lines, {sum(map(len, narrator.results))} takes; "
              f"originals kept after retry={report['originals_kept_after_retry']}; held={narrator.holds}; "
              f"synthesis={report['synthesis_ms']}ms, verification={report['verification_ms']}ms")
        if os.getenv("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
                print("```json\n" + json.dumps(report, indent=2) + "\n```", file=summary)
    inspect_preview(path, timeline)
    if not narrator:
        # Private viewing copy; never replace the inspected master or its digest.
        subprocess.run(["ffmpeg", "-nostdin", "-n", "-v", "error", "-i", str(path),
                        "-i", str(path.with_suffix(".en.srt")), "-i", str(path.with_suffix(".ta.srt")),
                        "-map", "0:v", "-map", "0:a", "-map", "1:s", "-map", "2:s",
                        "-c", "copy", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
                        "-metadata:s:s:1", "language=tam", "-disposition:s:0", "0", "-disposition:s:1", "0",
                        "-metadata", "title=The Third Bell - timing preview only", "-movflags", "+faststart",
                        str(path.with_stem(path.stem + "-preview"))], check=True, timeout=90)
    if narrator and (narrator.count != len(ENGLISH) or narrator.holds):
        raise SystemExit(f"Speech held on {len(narrator.holds)} shots; no release")
