"""Silent motion test of the original pilot artwork, never a publishable master."""
import json
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

from PIL import ImageDraw, ImageFont

import pilot_motion
from render_review import check_scene_motion


FPS = 30
SECONDS = 2


def render(path):
    font = ImageFont.load_default(size=26)
    with subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "rawvideo",
                           "-pixel_format", "rgb24", "-video_size", "1080x1920", "-framerate", str(FPS),
                           "-i", "pipe:0", "-an", "-c:v", "libx264", "-crf", "16", "-preset", "veryfast",
                           "-threads", "2", "-pix_fmt", "yuv420p", str(path)], stdin=subprocess.PIPE) as encoder:
        for shot in pilot_motion.SHOTS:
            for i in range(SECONDS * FPS):
                image = pilot_motion.frame(shot, i / FPS)
                ImageDraw.Draw(image).text((64, 72), "MOTION TEST / NO RELEASE", fill="white", font=font)
                encoder.stdin.write(image.tobytes())
    if encoder.returncode:
        raise RuntimeError("Motion encode failed")
    video, = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(path)],
        timeout=90))["streams"]
    shots = pilot_motion.SHOTS
    if ((video["width"], video["height"], video["codec_name"], video["pix_fmt"]) != (1080, 1920, "h264", "yuv420p")
            or Fraction(video["avg_frame_rate"]) != FPS or int(video["nb_read_frames"]) != len(shots)*SECONDS*FPS):
        raise ValueError("Motion preview frame count, geometry or encoding mismatch")
    check_scene_motion(path, [dict(start_seconds=i*SECONDS, rendered_duration_seconds=SECONDS)
                              for i in range(len(shots))])
    print(f"::notice::{len(shots)} shots decoded at 1080x1920, {FPS} fps; silent preview only")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        render(Path(folder) / "motion.mp4")
