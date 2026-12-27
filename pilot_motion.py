"""Original cut-paper motion inserts for the six clues in The Third Bell."""
import json
import math
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import first_season

W, H = 1080, 1920
INK, TEAL, LIGHT = "#08181e", "#21505a", "#619391"
BRASS, GOLD, CREAM = "#b65e29", "#fab657", "#ffe1a0"
SHOTS = ("bell", "balcony", "watch", "tea", "grille", "knot")
DIRECTIONS = (
    "Swinging brass bell, Meena cuts power, then the bell swings again.",
    "Ravi looks away. Pan across balcony seats to one amber-lit empty seat.",
    "Meena questions Ravi. Hold his reaction, then cut to a silver wristwatch.",
    "Third bell. Meena looks down. A cotton cord shifts across ripples in spilled tea.",
    "Meena questions the mechanism. Follow the taut cord beneath the amber-lit ticket grille.",
    "Meena holds the knot, meets Ravi's eyes and hears his warning in close-up.",
)


def matches(episode):
    if episode.get("series_id") != "third-bell-s1" or episode.get("part_number") != 1:
        return False
    scenes = episode["scenes"]
    return (not any(sc.get("portrait_of") for sc in scenes)
            and [sc.get("visual_query") for sc in scenes] ==
            [sc["visual_query"] for sc in first_season.pilot()["scenes"]])


def direct(episode, directions=None):
    if not matches(episode):
        return episode
    shots = []
    for scene, direction in zip(episode["scenes"], directions or DIRECTIONS, strict=True):
        prompt = "Original 9:16 cut-paper mystery illustration, teal rain and amber light. " + direction
        shots.append(dict(scene, visual_prompt=prompt, camera=direction, shot_direction=direction))
    return dict(episode, scenes=shots)


@lru_cache(maxsize=1)
def backdrop():
    y, x = np.ogrid[:H, :W]
    glow = np.maximum(0, 1 - ((x-430)/850)**2 - ((y-690)/1080)**2)**2
    grain = np.random.default_rng(17).normal(0, 3, (H, W))
    return Image.fromarray(np.stack([np.clip(base + gain*glow + grain, 0, 255)
        for base, gain in ((9, 46), (23, 96), (28, 98))], axis=-1).astype("uint8"))


def cord(draw, points):
    for width, color in ((40, INK), (29, BRASS), (21, GOLD), (9, CREAM)):
        draw.line(points, color, width, joint="curve")


def frame(shot, t):
    image = backdrop().copy()
    d = ImageDraw.Draw(image)
    drift = math.sin(t * 1.4)
    for i in range(145):
        y = int((i*419 + t*(640 if i % 3 else 960)) % 2050) - 100
        x = (i*157 - y//5) % 1160
        d.line((x, y, x-12, y+60), TEAL if i % 4 else LIGHT, 2)
    light = ImageDraw.Draw(image, "RGBA")
    light.polygon([(0, 40), (1080, 750), (1080, 1130), (0, 180)], (255, 202, 113, 34))
    for i in range(46):
        x, y = (i*97 + int(12*t)) % W, (i*73 - int(t*26)) % H
        light.ellipse((x, y, x+5, y+5), (255, 220, 145, 150))
    if shot == "bell":
        angle = .23 * math.sin(3*t)
        def swing(x, y):
            return (540+x*math.cos(angle)-y*math.sin(angle), 380+y*math.cos(angle)+x*math.sin(angle))
        cord(d, [(540, 0), (540, 390)])
        d.ellipse((484, 325, 596, 437), INK, GOLD, 18)
        for width, color in ((1, INK), (.94, BRASS), (.73, GOLD), (.42, CREAM)):
            edge = [(-300, 535), (-225, 415), (-197, 205), (-155, 124), (-70, 73),
                    (0, 62), (75, 73), (160, 124), (199, 205), (224, 415), (300, 535)]
            d.polygon([swing(-290+(x+290)*width, y) for x,y in edge], color)
        for y in (175, 395, 424):
            d.line([swing(-186, y), swing(186, y)], BRASS, 12)
        rim = [swing(300*math.cos(i*.05), 530+65*math.sin(i*.05)) for i in range(127)]
        d.polygon(rim, INK, GOLD, 15)
        x, y = swing(140*math.sin(3*t-.7), 564)
        d.ellipse((x-59,y-59,x+59,y+59), BRASS, GOLD, 10)
        for r in (369, 412):
            d.arc((540-r, 770-r, 540+r, 770+r), -22, 18, CREAM, 6)
    elif shot == "balcony":
        for y in (220, 490, 760, 1030, 1300):
            for i in range(-1, 5):
                x = i*305 + int(62*drift) + (y//270 % 2)*125
                focus = y == 760 and i == 1
                color = "#ab3d24" if focus else "#0c2b36"
                d.rounded_rectangle((x,y,x+285,y+320), 72, color, GOLD if focus else LIGHT, 8)
                d.rounded_rectangle((x+28,y+28,x+257,y+255), 50, None, BRASS if focus else TEAL, 8)
                for k in range(3):
                    d.ellipse((x+75+60*k,y+89,x+87+60*k,y+101), GOLD if focus else TEAL)
                d.rounded_rectangle((x+8,y+195,x+278,y+264), 25, INK, BRASS if focus else TEAL, 9)
        light.polygon([(640,0),(740,0),(640,1030),(235,1030)], (255, 178, 66, 45))
    elif shot == "watch":
        for y in range(-60, H, 80):
            d.rounded_rectangle((369,y,711,y+76), 15, LIGHT, INK, 6)
            d.rectangle((433,y,645,y+64), TEAL)
        for r, color in ((414, INK), (391, "#bad0c9"), (365, LIGHT), (337, INK)):
            d.ellipse((540-r,760-r,540+r,760+r), color)
        def point(i, r):
            a = math.pi*i/30
            return (540+r*math.sin(a),760-r*math.cos(a))
        for i in range(60):
            d.line([point(i, 312),point(i, 261 if i%5==0 else 290)], CREAM, 12 if i%5==0 else 4)
        for i, r, width, color in ((48,172,26,CREAM),(10,251,17,CREAM),(27+t,282,7,GOLD)):
            d.line([point(i,-42),point(i,r)], color, width)
        d.ellipse((510,730,570,790), BRASS, GOLD, 9)
    elif shot == "tea":
        d.ellipse((-150,590,1210,1150), "#482c24", BRASS, 12)
        for i in range(4):
            r = int((i*130 + t*115) % 520)
            d.ellipse((515-r,855-r//3,515+r,855+r//3), None, BRASS, 5)
        d.ellipse((621,355,974,628), None, CREAM, 47)
        d.polygon([(192,350),(760,350),(696,705),(260,705)], "#cec7a2")
        d.ellipse((260,627,696,742), "#cec7a2")
        d.ellipse((192,265,760,445), "#512c20", CREAM, 22)
        d.arc((237,317,711,405), 0, 166, GOLD, 6)
        cord(d, [(x, 935 + int(39*math.sin(x/170+t*2))) for x in range(-30,1120,10)])
    else:
        d.rectangle((0,240,W,1010), "#5f3927")
        for i in range(10):
            x = i*125-40
            d.rectangle((x,270,x+87,989), BRASS if i%3 else GOLD)
        for x in range(0, W+250, 180):
            d.polygon([(x-140,219),(x-108,219),(x+38,1010),(x+6,1010)], INK)
            d.polygon([(x+140,219),(x+172,219),(x+26,1010),(x-6,1010)], INK)
        d.rectangle((0,1010,W,H), INK)
        d.rectangle((0,1010,W,1042), BRASS)
        if shot == "grille":
            x = int(515+drift*50)
            cord(d, [(140,1720),(x,1012),(x+70,925)])
            d.rectangle((0,851,W,944), TEAL, INK, 13)
            for x in range(0,W,90):
                d.ellipse((x,886,x+18,904), LIGHT)
        else:
            x = int(540 + drift*105)
            cord(d, [(0,900),(x,810),(W,690)])
            for sign in (-1,1):
                cord(d, [(x+int(147*math.cos(i*.05)),810+int(151*math.sin(i*.05+sign*.8)))
                         for i in range(127)])
            for i in range(-2,3):
                cord(d, [(x+i*31-24,661),(x+i*31+24,962)])
    return image


def render(root):
    paths = []
    root = Path(root)
    root.mkdir(exist_ok=True, parents=True)
    for shot in SHOTS:
        path = root / f"{shot}.mp4"
        if not path.exists():
            tmp = root / f"{shot}.part.mp4"
            with subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", f"{W}x{H}", "-r", "15", "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                    "-threads", "2", "-crf", "16", "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE) as proc:
                for n in range(225):
                    proc.stdin.write(frame(shot, n/15).tobytes())
            if proc.returncode:
                raise RuntimeError(f"Clue animation failed: {shot}")
            tmp.replace(path)
        path.with_suffix(".json").write_text(json.dumps(
            dict(source=f"pilot_motion.py:{shot}", license="Original procedural artwork")))
        paths.append(path)
    return paths
