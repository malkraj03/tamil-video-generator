"""Articulated two-person EVA rig. Metres, Y up, faces point along +Z."""

import subprocess
import sys
from functools import lru_cache
from math import ceil, cos, radians, sin
from pathlib import Path

import moderngl
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
WHITE, RUBBER, STEEL, BAND, GLASS, LAMP, LED, GOLD, FABRIC = range(9)


def matrix(x=0, y=0, z=0, yaw=0, pitch=0, roll=0):
    a, b, c, d, e, f = cos(yaw), sin(yaw), cos(pitch), sin(pitch), cos(roll), sin(roll)
    return np.array(
        [
            [a * e + b * d * f, b * d * e - a * f, b * c, x],
            [c * f, c * e, -d, y],
            [a * d * f - b * e, a * d * e + b * f, a * c, z],
            [0, 0, 0, 1],
        ],
        dtype="f4",
    )


@lru_cache(maxsize=32)
def surface(power, rings):
    u, v = np.meshgrid(np.linspace(0, 2 * np.pi, 2 * rings + 1), np.linspace(-np.pi / 2, np.pi / 2, rings + 1))
    p = np.stack([np.cos(v) * np.sin(u), np.sin(v), np.cos(v) * np.cos(u)], axis=-1).reshape(-1, 3)
    p[np.abs(p) < 1e-10] = 0
    k = np.arange(len(p)).reshape(u.shape)[:-1, :-1].ravel()[:, None]
    w = u.shape[1]
    return np.sign(p) * abs(p) ** power, np.sign(p) * abs(p) ** (2 - power), (k + [0, 1, w, w, 1, w + 1]).ravel()


class Rig:
    def __init__(self, ctx, program):
        self.vertices, self.indices, self.count = [], [], 0
        self.build()
        self.vbo = ctx.buffer(np.vstack(self.vertices).astype("f4"))
        self.ibo = ctx.buffer(np.concatenate(self.indices).astype("i4"))
        self.vao = ctx.vertex_array(
            program, [(self.vbo, "3f 3f 1f 1f", "point", "normal", "kind", "joint")], self.ibo
        )

    def part(self, bone, material, xyz, size, power=0.26, rings=7, **angles):
        p, n, indices = surface(power, rings)
        rot = matrix(**angles)[:3, :3].T
        self.vertices.append(
            np.column_stack(
                [(p * size) @ rot + xyz, (n / size) @ rot, np.full(len(p), material), np.full(len(p), bone)]
            )
        )
        self.indices.append(indices + self.count)
        self.count += len(p)

    def build(self):
        p = self.part
        # Pressure shell and curved coated visor, surrounded by gasket and lock ring.
        p(1, WHITE, (0, 0, 0), (0.225, 0.238, 0.236), 0.88, 40)
        for k, z, x, y in [
            (RUBBER, 0.104, 0.219, 0.203),
            (STEEL, 0.115, 0.216, 0.197),
            (RUBBER, 0.121, 0.211, 0.192),
            (GLASS, 0.123, 0.205, 0.184),
        ]:
            p(1, k, (0, 0, z), (x, y, 0.149 if k == GLASS else 0.134), 0.79, 48 if k == GLASS else 26)
        for side in (-1, 1):
            for k, x, r in [
                (RUBBER, 0.213, 0.09),
                (STEEL, 0.224, 0.079),
                (WHITE, 0.236, 0.067),
                (BAND, 0.245, 0.044),
                (STEEL, 0.251, 0.029),
            ]:
                p(1, k, (side * x, -0.009, -0.01), (0.014, r, r), 0.58, 11)
            for j in range(8):
                p(
                    1,
                    STEEL,
                    (side * 0.25, 0.057 * sin(j * 0.785) - 0.009, 0.057 * cos(j * 0.785) - 0.01),
                    (0.004,) * 3,
                    0.7,
                )
            p(1, RUBBER, (side * 0.174, 0.167, 0.065), (0.049, 0.043, 0.068))
            p(1, WHITE, (side * 0.174, 0.169, 0.071), (0.046, 0.039, 0.064))
            p(1, STEEL, (side * 0.174, 0.168, 0.14), (0.036, 0.031, 0.011))
            p(1, LAMP, (side * 0.174, 0.168, 0.152), (0.028, 0.021, 0.005))
            for j in range(7):
                p(1, RUBBER, (side * 0.22, 0.103 + j * 0.006, -0.057), (0.006, 0.0016, 0.046))
            p(0, STEEL, (side * 0.26, -0.231, -0.251), (0.044, 0.173, 0.055))
            p(0, RUBBER, (side * 0.26, -0.022, -0.25), (0.009, 0.09, 0.009))
            p(0, BAND, (side * 0.26, 0.067, -0.25), (0.011, 0.009, 0.011))
            for j in range(6):
                p(0, RUBBER, (side * 0.291, -0.46 - j * 0.023, -0.246), (0.005, 0.006, 0.093))
        for i in range(3):
            p(1, BAND, (0, 0.237 - i * 0.004, -0.013 - i * 0.03), (0.084, 0.004, 0.009))
        for j, k in enumerate([STEEL, RUBBER, STEEL, BAND, RUBBER]):
            p(0, k, (0, -0.211 - 0.015 * j, 0), (0.206, 0.012, 0.209), 0.52, 16)
        p(0, FABRIC, (0, -0.552, 0), (0.278, 0.315, 0.188), 0.52, 18)
        p(0, RUBBER, (0, -0.516, -0.229), (0.298, 0.362, 0.139))
        p(0, WHITE, (0, -0.51, -0.245), (0.289, 0.35, 0.134))
        p(0, BAND, (0, -0.332, -0.25), (0.292, 0.031, 0.137))
        p(0, STEEL, (0, -0.455, 0.187), (0.185, 0.138, 0.065))
        p(0, WHITE, (0, -0.451, 0.198), (0.18, 0.13, 0.062))
        p(0, RUBBER, (0, -0.428, 0.259), (0.148, 0.06, 0.009))
        for i in range(7):
            p(0, LED, (-0.11 + i * 0.019, -0.418, 0.27), (0.006, 0.022, 0.002))
        for i in range(4):
            p(0, STEEL, (-0.108 + i * 0.071, -0.53, 0.263), (0.022, 0.019, 0.016), 0.63)
            p(0, RUBBER, (-0.108 + i * 0.071, -0.53, 0.279), (0.014, 0.004, 0.003), roll=0.41)
        for i in range(3):
            p(0, GOLD, (0.068, -0.415 - i * 0.014, 0.27), (0.04, 0.002, 0.002))
        for side in (-1, 1):
            p(0, RUBBER, (side * 0.176, -0.655, 0.158), (0.061, 0.061, 0.035), 0.82)
            for i in range(34):
                angle = 2.9 * i / 33
                p(
                    0,
                    STEEL if i % 3 == 0 else RUBBER,
                    (
                        side * (0.176 + 0.103 * sin(angle)),
                        -0.655 - 0.135 * sin(angle),
                        0.19 - 0.24 * (1 - cos(angle)),
                    ),
                    (0.034, 0.034, 0.028),
                    0.86,
                    5,
                )
            for bone in (2 if side < 0 else 4, 3 if side < 0 else 5):
                p(bone, FABRIC, (0, -0.157, 0), (0.108, 0.216, 0.11), 0.68, 12)
                for i in range(10):
                    p(
                        bone,
                        FABRIC,
                        (0, -0.05 - 0.025 * i, 0),
                        (0.111 + 0.004 * sin(i * 4), 0.031, 0.113),
                        0.84,
                        8,
                        roll=0.11 * sin(i),
                    )
                for y, k in [(-0.026, STEEL), (-0.046, RUBBER), (-0.092, BAND), (-0.266, STEEL), (-0.285, RUBBER)]:
                    p(bone, k, (0, y, 0), (0.117, 0.023 if k == BAND else 0.012, 0.117), 0.56, 10)
                if bone in (3, 5):
                    p(bone, WHITE, (0, -0.373, 0), (0.075, 0.093, 0.058), 0.62)
                    for i in range(4):
                        x = (i - 1.5) * 0.033
                        p(bone, FABRIC, (x, -0.463, 0.013), (0.019, 0.064, 0.024), 0.66)
                        p(bone, RUBBER, (x, -0.514, 0.031), (0.018, 0.031, 0.021), 0.8)
                    p(bone, FABRIC, (-side * 0.067, -0.401, 0.05), (0.025, 0.07, 0.03), 0.7, roll=-side * 0.35)
            p(0, FABRIC, (side * 0.139, -1.10, 0), (0.135, 0.38, 0.154), 0.53, 14)
            p(0, FABRIC, (side * 0.155, -1.52, 0.005), (0.121, 0.269, 0.123), 0.55, 12)
            for i in range(8):
                p(
                    0,
                    RUBBER if i == 3 else FABRIC,
                    (side * 0.15, -1.30 - i * 0.023, 0.009),
                    (0.133, 0.029, 0.137),
                    0.67,
                )
            p(0, WHITE, (side * 0.157, -1.79, 0.048), (0.132, 0.121, 0.214), 0.58)
            p(0, RUBBER, (side * 0.157, -1.90, 0.048), (0.133, 0.024, 0.216), 0.34)
            for i in range(6):
                p(0, STEEL, (side * 0.157, -1.922, 0.21 - i * 0.066), (0.113, 0.009, 0.014))
        for j, k in enumerate([RUBBER, BAND, STEEL]):
            p(0, k, (0, -0.82 - j * 0.03, 0), (0.27, 0.024, 0.20), 0.45)


def bones(side, distance, time, touch, reach, tap, nod):
    drift = 1 - touch
    body = matrix(
        side * distance,
        drift * 0.063 * sin(time * 0.88 + side),
        drift * 0.05 * side,
        roll=side * (0.135 + 0.34 * touch) + 0.07 * drift * sin(time * 0.57),
    ) @ matrix(yaw=-side * (0.83 + 0.74 * touch), pitch=0.07 * drift * sin(time))
    head = matrix(
        yaw=-side * drift * (0.13 * cos(time * 0.72) + 0.14), pitch=nod + 0.035 * sin(time * 1.56) + 0.40 * touch
    )
    result = [body, body @ head]
    for arm in (-1, 1):
        lift = reach if arm == side else 0
        rest = -0.19 - 0.09 * sin(time + arm) + 0.26 * touch
        upper = body @ matrix(
            0.304 * arm,
            -0.36,
            0,
            pitch=rest * (1 - lift) - 1.2 * lift,
            roll=arm * (0.22 + 0.07 * sin(time * 1.6) * (1 - lift)),
        )
        lower = upper @ matrix(0, -0.31, 0, pitch=-0.30 - lift * 2.06, roll=arm * (0.10 - 0.14 * tap) * lift)
        result.extend([upper, lower])
    return np.stack(result)


def drawing():
    """The same suit colours and two/three-tap motif in the childhood wall drawing."""
    rng = np.random.default_rng(43)
    image = Image.new("RGB", (1600, 1600), "#f6debb")
    pen = ImageDraw.Draw(image)

    def crayon(points, ink):
        for _ in range(5):
            xy = np.array(points) + rng.normal(0, 1.8, (len(points), 2))
            pen.line([tuple(p) for p in xy], fill=ink, width=2)

    def circle(x, y, r, ink):
        crayon([(x + r * cos(v), y + r * sin(v)) for v in np.linspace(0, 6.3, 42)], ink)

    for side, ink in [(-1, "#b3412a"), (1, "#26738c")]:
        x = 800 + side * 186
        y = 768 - side * 21
        circle(x, y, 93, ink)
        circle(x, y, 73, ink)
        crayon([(x - 47, y + 81), (x - 63, y + 243), (x + 66, y + 242), (x + 46, y + 82)], ink)
        for j in (-1, 1):
            circle(x + j * 25, y - 12, 6, ink)
            crayon([(x + j * 31, y + 242), (x + j * 47, y + 324), (x + j * 80, y + 317)], ink)
            crayon(
                [(x + j * 53, y + 118), (x + j * 119, y + 145), (x + j * 186, y + 78 if j * side > 0 else 912)],
                ink,
            )
        crayon([(x - 33, y + 18), (x - 15, y + 32), (x + 15, y + 33), (x + 33, y + 17)], ink)
        for k in range(2 if side < 0 else 3):
            circle(x - 20 + 22 * k, y + 149, 6, ink)
    for _ in range(80):
        x, y = rng.integers(0, 1600, 2)
        if abs(x - 800) < 370 and 620 < y < 1130:
            continue
        r = rng.integers(11, 40)
        crayon([(x + r * cos(i * 2.513), y + r * sin(i * 2.513)) for i in range(6)], "#bf8935")
    circle(820, 490, 90, "#7c5438")
    crayon([(820 + 178 * cos(v), 490 + 40 * sin(v) - 55 * cos(v)) for v in np.linspace(0, 6.3, 80)], "#7c5438")
    return image


class Orbit:
    def __init__(self, width=1080, height=1920):
        options = {"backend": "egl"} if sys.platform.startswith("linux") else {}
        self.ctx = moderngl.create_standalone_context(require=330, **options)
        self.screen = self.ctx.simple_framebuffer((width, height))
        self.screen.use()
        self.program = self.ctx.program(
            vertex_shader=(ROOT / "assets/orbit.vert").read_text(),
            fragment_shader=(ROOT / "assets/orbit.frag").read_text(),
        )
        self.rig = Rig(self.ctx, self.program)
        self.bg = self.ctx.vertex_array(self.program, [])
        with Image.open(ROOT / "assets/blue-marble.jpg") as img:
            self.earth = self.ctx.texture(img.size, 3, img.convert("RGB").tobytes())
        self.earth.build_mipmaps()
        self.earth.use(0)
        sketch = drawing()
        self.wall = self.ctx.texture(sketch.size, 3, sketch.tobytes())
        self.wall.build_mipmaps()
        self.wall.use(1)
        self.program["wall"].value = 1
        self.program["earth"].value = 0
        self.program["size"].value = (width, height)
        self.ctx.enable(moderngl.DEPTH_TEST)

    def memory(self, t, x, scale, impact):
        self.screen.clear()
        self.program["actor"].value = 0
        self.program["memory"].value = (x, scale, impact)
        self.program["time"].value = t
        self.bg.render(vertices=3)
        return self.screen.read(components=3, alignment=1)

    def paint(self, t, camera, target, roll, distance, touch, gesture, tilt, light):
        p = self.program
        p["memory"].value = (0, 0, 0)
        self.screen.clear()
        forward = np.subtract(target, camera, dtype=float)
        forward /= np.linalg.norm(forward)
        right = np.cross(forward, [sin(roll), cos(roll), 0])
        right /= np.linalg.norm(right)
        p["basis"].write(np.array([right, np.cross(right, forward), forward], "f4").tobytes())
        p["eye"].value = tuple(camera)
        p["time"].value = t
        p["sunrise"].value = light
        p["actor"].value = 0
        self.bg.render(vertices=3)
        for side in (-1, 1):
            p["actor"].value = side
            pos = bones(side, distance, t, touch, *gesture[side], tilt[side])
            p["pose"].write(pos.transpose(0, 2, 1).astype("f4").tobytes())
            self.rig.vao.render()
        return self.screen.read(components=3, alignment=1)


def render_shot(board, path, width, height):
    """Render the same rig on the measured production shot timeline."""
    stage = Orbit(width, height)
    shot = board["shot"]
    action = shot["eva"]["action"]
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        "30",
        "-i",
        "-",
        "-vf",
        "vflip",
        "-an",
        "-c:v",
        "libx264",
        "-crf",
        "16",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]
    try:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
            for frame in range(ceil(board["duration"] * 30)):
                t = board["clock"] + frame / 30
                u = min(1.0, frame / max(1, board["action"] * 30 - 1))
                v = u * u * (3 - 2 * u)
                angle, y, r = (x + (z - x) * v for x, z in zip(shot["from"], shot["to"], strict=True))
                camera = [r * sin(radians(angle)), y, r * cos(radians(angle))]
                touch = v if action == "approach" else float(action == "contact")
                gesture = {-1: (0, 0), 1: (0, 0)}
                if action.endswith("_signal"):
                    gesture[-1 if action == "red_signal" else 1] = (min(1, v * 2.5), 0.5 + 0.5 * sin(u * 19))
                encoder.stdin.write(
                    stage.paint(
                        t,
                        camera,
                        shot["target"],
                        0.04 * sin(t),
                        0.73 - 0.463 * touch,
                        touch,
                        gesture,
                        {-1: 0.06 * sin(t), 1: 0.05 * cos(t)},
                        0.22 if shot["light"] == "night" else 0.83,
                    )
                )
        if encoder.returncode:
            raise RuntimeError("Orbital shot encode failed")
    finally:
        stage.ctx.release()
