"""Shared deterministic 3D export, captions and audio finishing."""
import json
import subprocess
from pathlib import Path

import config
from caption_engine import write_srt
from quality_control import master_video_audio
from tts_engine import SentenceAudio
from video_engine import _generate_ambient_music

ROOT = Path(__file__).resolve().parent


def render_animated_video(board, narration, run_id, manifest, width=1080,
                          height=1920, fps=30, mood="neutral"):
    output = config.VIDEO_DIR / f"{run_id}.mp4"
    board["video_path"] = str(output)
    manifest.write_text(json.dumps(board, ensure_ascii=False, indent=2), encoding="utf-8")
    silent = config.TEMP_DIR / f"{run_id}_silent.mp4"
    subprocess.run([
        "node", str(ROOT / "animation/render.mjs"), "--manifest", str(manifest),
        "--width", str(width), "--height", str(height), "--fps", str(fps),
        "--output", str(silent),
    ], check=True)
    music = config.AUDIO_DIR / f"{run_id}_music.mp3"
    _generate_ambient_music(board["duration"], music, mood=mood)
    captions = [
        SentenceAudio(
            sentence=beat["narration"], audio_path=narration,
            duration_s=beat["end"] - beat["start"], scene_idx=i,
            section=beat["label"], subtitle=beat["english"], gap_after_s=0,
        ) for i, beat in enumerate(board["beats"])
    ]
    write_srt(captions, output.with_suffix(".en.srt"), max_words=7)
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(narration),
        "-i", str(music), "-filter_complex",
        "[2:a]volume=0.055[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[a]",
        "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(output),
    ], check=True)
    master_video_audio(output)
    return output
