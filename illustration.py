"""Small data-only drawing language for vertical stories and demonstrations."""

import math
import re
from functools import lru_cache

import skia as sk

import night_ink
import tea_stage
from courtyard_art import CourtyardArt, PROPS
from film_art import Art, ease, gradient
from resilience import RejectedOutput

SETS = ("courtyard", "courtyard_dusk", "workbench", "night", "cinema", "cutaway", "tea_stall", "moon_lane")
CAST = {"shopkeeper": "lead", "night_spirit": "visitor"}
GEARS = {"drive_gear": 12, "driven_gear": 24}
COMEDY_RIGS = """
For a village comedy you can stage a two-person conversation in set tea_stall.
Use art shopkeeper for the bearded adult male lead, night_spirit for a glowing female visitor.
Their origin is between their eyes; use scale 0.50, y=350, lead x=150 and visitor x=396.
Use expressive head tilts and movement toward or away from the action. Reuse each by name.
The current speaker alone talks. Keep the important returning prop a separate named layer.
Do not use these rigs for other identities. The foreground counter begins at y=540.
"""
CAMERAS = ("locked", "push", "pull", "track", "tilt")
LAYER = {
    "name": {"type": "STRING"},
    "art": {"type": "STRING"},
    "poses": {"type": "ARRAY", "minItems": 2, "maxItems": 6,
              "items": {"type": "ARRAY", "minItems": 4, "maxItems": 4, "items": {"type": "NUMBER"}}},
}
SCHEMA = {
    "type": "OBJECT",
    "required": ["set", "move", "layers"],
    "properties": {
        "set": {"type": "STRING", "enum": list(SETS)},
        "move": {"type": "STRING", "enum": list(CAMERAS)},
        "layers": {
            "type": "ARRAY",
            "items": {"type": "OBJECT", "required": list(LAYER), "properties": LAYER},
        },
    },
}

BRIEF = """
Direct an ORIGINAL illustrated motion film, not stock footage. For each scene add a motion object
{set,move,layers}. Set is courtyard (Tamil fields and plaster wall), workbench (timber tabletop),
courtyard_dusk (same house at dusk), night (stars), cinema (auditorium), tea_stall or cutaway (warm paper).
Use the following named art strings instead of approximating these props with basic shapes:
clay_pot or cut_pot (same empty clay vessel, outside or open cross section, centre pivot, 300x276);
tomato (64x58); paddy (golden rice stalk bundle 140x160); oil_lamp (lit earthen lamp 98x90).
For a cited external gear reduction ONLY, use drive_gear then driven_gear as adjacent layers.
Use two poses [180,360,1,0] to [180,360,1,360] for the small 12-tooth wheel and two
[360,360,1,0] poses for the large 24-tooth wheel. The renderer locks their centres and
turns the large wheel backwards half as far. Do not add a second independent drive.
Match the scale of hands and props; use the cutaway only to show a narrated interior.
Switch from clay_pot to cut_pot under a distinct layer name. Light flicker is not an action.
Move is locked, push, pull,
track or tilt. Prefer a locked master with real movement, then a closer view of the cause.
Open mid-action on a telling detail, pull out to reveal its surroundings, then cut
on movement to the consequence. For a push, keep the clue near centre and separate
its silhouette from the background. Use track to follow travel, not as idle drift.
Use one visual language: warm gouache shapes, restrained texture, consistent upper-right light,
elliptical rims, contrast at contact. Make the story readable on mute. Carry objects, costume,
location, hand and screen direction across cuts. Stage setup, action, visible consequence and hold.
Each layer in back-to-front order is {name,art,poses}. Design 2-10 layers per scene. Use short unique
English names. Reuse a previous design by its EXACT name with art "reuse"; never redefine it.
On a 540x960 canvas keep key action in x70..440 y230..510 above captions. Poses are 2-6 evenly spaced
[x,y,scale,angleDegrees] arrays, positive scale 0.15..4.0. Different layers must move RELATIVE to each
other; animate causes AND responses. Repeat a pose to hold. No zoom-only movement.
Art is a single string of 1-32 semicolon-separated shapes, all coordinates LOCAL to the pivot (0,0).
Use only E RRGGBB cx cy radiusX radiusY, R RRGGBB left top width height cornerRadius,
L RRGGBB strokeWidth x1 y1 x2 y2 ..., P RRGGBB x1 y1 x2 y2 x3 y3 ... (solid polygon).
Integer coords -540..540. Use 8+ shapes across the shot: seams, inset shade planes, glints, details.
Example layer: {"name":"coin","art":"E 9C5426 0 4 36 34;E F1B244 0 0 36 34;E FCD572 0 -2 29 27;L BF752D 4 -8 0 8 0","poses":[[118,310,1,0],[190,380,1,90],[265,463,1,210]]}.
Draw what is actually narrated, not that example. No letters or numbers in the drawing.
For close interaction you may use art "hand" (right index fingertip at pivot, wrist extends down-left).
For a full-body village demonstrator use art "farmer" (feet at pivot, height 350, faces right).
To animate her carrying, lifting or setting down an object, put its layer immediately after hers,
name it "held:objectName", and place its grip pivot at x+55..105,y-220..-125 relative to her feet
at scale 1. Her hands follow the grip. Do not use her for other identities.
Never invent facts, force village settings on other topics, or show an unsupported physical process.
"""


@lru_cache(maxsize=256)
def parse_art(text):
    if not isinstance(text, str) or len(text) > 2400 or text.count(";") >= 32:
        raise RejectedOutput("Invalid illustration size")
    result = []
    for shape in text.split(";"):
        fields = shape.split()
        if len(fields) < 3 or not re.fullmatch("[0-9a-fA-F]{6}", fields[1]):
            raise RejectedOutput("Use shape, six-digit fill and integer coordinates")
        kind, hue, *args = fields
        if not all(re.fullmatch(r"-?\d{1,3}", n) and abs(int(n)) <= 540 for n in args):
            raise RejectedOutput("Out-of-bounds illustration coordinate")
        v = tuple(map(int, args))
        valid = (
            (kind == "E" and len(v) == 4 and min(v[2:]) > 0)
            or (kind == "R" and len(v) == 5 and min(v[2:4]) > 0 and v[4] >= 0)
            or (kind == "L" and 5 <= len(v) <= 41 and len(v) % 2 == 1 and 0 < v[0] <= 60)
            or (kind == "P" and 6 <= len(v) <= 40 and len(v) % 2 == 0)
        )
        if not valid:
            raise RejectedOutput("Invalid illustration primitive")
        result.append((kind, hue, v))
    return tuple(result)


def _pose_ok(p):
    return (
        isinstance(p, list)
        and len(p) == 4
        and all(type(n) in (int, float) and -1440 <= n <= 1440 for n in p)
        and -270 <= p[0] <= 810
        and -480 <= p[1] <= 1440
        and 0.15 <= p[2] <= 4
    )


def compile_scene(scene, library):
    motion = scene.get("motion")
    if (
        not isinstance(motion, dict)
        or motion.get("set") not in SETS
        or motion.get("move") not in CAMERAS
        or not isinstance(motion.get("layers"), list)
        or not 2 <= len(motion["layers"]) <= 10
    ):
        raise RejectedOutput("Missing illustrated set, camera or 2–10 moving layers")
    layers = []
    detail = 0
    for layer in motion["layers"]:
        if not isinstance(layer, dict):
            raise RejectedOutput("Missing illustration layer")
        name, art, poses = (layer.get(key) for key in LAYER)
        if not isinstance(name, str) or not name.strip() or len(name) > 60 or not isinstance(art, str):
            raise RejectedOutput("Invalid illustrated prop name or art")
        if art == "reuse":
            art = library.get(name)
        if not art or library.setdefault(name, art) != art:
            raise RejectedOutput("Undefined or changed recurring illustration: " + name)
        if not isinstance(poses, list) or not 2 <= len(poses) <= 6 or not all(map(_pose_ok, poses)):
            raise RejectedOutput("Use 2–6 bounded poses [x,y,scale,degrees]")
        if art in CAST and scene.get("speaker") not in CAST.values():
            raise RejectedOutput("Dialogue rig requires a known fictional speaker")
        comic = art in night_ink.ACTORS or art == "ink_bus"
        detail += 8 if comic or art in CAST or art in PROPS or art in GEARS or art in ("farmer", "hand") else len(parse_art(art))
        layers.append({"art": art, "poses": poses})
        if art in night_ink.ACTORS:
            if (not isinstance(scene.get("characters"), list) or name not in scene["characters"]
                    or any(row["art"] == art for row in layers[:-1])
                    or any(key != name and value == art for key, value in library.items())):
                raise RejectedOutput("Comic actor needs one matching cast identity")
            layers[-1]["speaking"] = scene.get("speaker") == name
        if art in CAST:
            layers[-1]["speaking"] = scene["speaker"] == CAST[art]
        if name.startswith("held:"):
            if len(layers) < 2 or layers[-2]["art"] != "farmer":
                raise RejectedOutput("Held prop must follow its actor")
            layers[-2]["grip"] = poses
    gears = [i for i, layer in enumerate(layers) if layer["art"] in GEARS]
    if gears:
        if (len(gears) != 2 or gears[1] != gears[0]+1
                or [layers[i]["art"] for i in gears] != list(GEARS)):
            raise RejectedOutput("Expected one meshing drive and driven gear pair")
        driver, follower = (layers[i] for i in gears)
        x, y, scale, _ = driver["poses"][0]
        if any(p[:3] != [x, y, scale] for p in driver["poses"]):
            raise RejectedOutput("Gear axle cannot drift")
        # Equal circular pitch. Half a tooth of phase puts a gap opposite a tooth.
        follower["poses"] = [[x + 180*scale, y, scale, 7.5-p[3]/2] for p in driver["poses"]]
        if not all(map(_pose_ok, follower["poses"])):
            raise RejectedOutput("Driven gear outside drawing bounds")
    if detail < 8:
        raise RejectedOutput("Illustration lacks detail")
    return {"set": motion["set"], "move": motion["move"], "layers": layers}


def interpolate(poses, u):
    step = min(1.0, max(0.0, u)) * (len(poses) - 1)
    i = min(int(step), len(poses) - 2)
    blend = ease(step - i)
    return tuple(a + (b - a) * blend for a, b in zip(poses[i], poses[i + 1], strict=True))


def background(a, setting, clock):
    if setting == "moon_lane":
        night_ink.lane(a, clock)
        return
    if setting == "tea_stall":
        tea_stage.stall(a, clock)
        return
    if setting == "cinema":
        a.theatre(clock)
        return
    if setting == "night":
        a.box(gradient(0, 0, 0, 960, "101636", "20475e", "10182e"), -200, -200, 940, 1360)
        for i in range(94):
            a.oval(
                "fff2bb",
                i * 141 % 660 - 60,
                i * 77 % 1100 - 60,
                0.8 + i % 3 * 0.5,
                alpha=0.65 + 0.24 * math.sin(clock + i),
            )
        return
    a.box(gradient(40, 840, 509, 70, "c38653", "efca91", "f8e4bf"), -200, -200, 940, 1360)
    if setting == "workbench":
        for i in range(-1, 10):
            y = i * 128
            a.box("965331", -110, y, 780, 4)
            for j in range(9):
                a.path(
                    "85482631",
                    (-110, y + 11 * j),
                    (111, y + 11 * j + 29, 349, y + 11 * j - 31, 670, y + 11 * j + 19),
                    w=2,
                )
            a.oval("89472743", i * 239 % 600, y + 71, 49, 9, w=2)
        return
    if setting in ("courtyard", "courtyard_dusk"):
        a.box(gradient(0, 56, 0, 535, "6abed1", "d8efde"), -100, -100, 780, 619)
        for x, y in ((370, 180), (466, 224)):
            x += 4 * math.sin(clock * 0.3)
            a.oval("fff9e5", x, y, 42, 9)
            a.oval("fff9e5", x - 8, y - 6, 17, 13)
            a.oval("fff9e5", x + 14, y - 3, 13, 9)
        a.path("63a77b", (-100, 311), (373, 186, 676, 312), (676, 512), (-100, 512))
        a.box("d6bf56", -100, 336, 780, 183)
        for j in range(6):
            a.path("94a756", (-60, 377 + 20 * j), (649, 351 + 20 * j), w=7)
        for j in range(85):
            x, y = 320 + j * 37 % 320, 365 + j * 61 % 150
            a.path("92874088", (x, y), (x + 2, y - 12, x + 7 + math.sin(j + clock) * 2, y - 17), w=2)
        for x, y in ((372, 340), (506, 353)):
            a.box("ca8f52", x, y - 28, 39, 29)
            a.box("643825", x + 16, y - 18, 9, 19)
            a.path("ae713b", (x - 8, y - 28), (x + 20, y - 52), (x + 48, y - 28))
        for x, scale in ((438, 0.88), (556, 0.65)):
            with a.at(x, 366, scale):
                a.path("835337", (0, 0), (-24, -104, 0, -209), w=11)
                for k in range(8):
                    with a.at(0, -209, 1, k * 31 - 32 + 3 * math.sin(clock * 2 + k)):
                        a.path("29735a", (0, 0), (36, -41, 96, 5), (44, -19, 0, 0))
        a.box("efd6ad", -100, 22, 415, 497)
        a.path("8c533731", (-100, 90), (305, 91), (305, 132), (241, 133), (221, 142), (-100, 149))
        for i in range(72):
            x, y = i * 73 % 441 - 40, 28 + i * 23 % 65
            a.path("80492822", (x, y), (x + 1, y + 4), w=1)
        a.box("a24931", -100, 459, 415, 60)
        a.box("92402b", -100, 441, 415, 5)
        a.box("85492a", 305, 76, 19, 446)
        a.box("b46536", 319, 76, 5, 446)
        for i in range(-8, 34):
            x = i * 14
            a.path(
                ("bc7832", "d89944", "e8ac57")[i % 3],
                (x, -80),
                (x + 20, -80),
                (x - 46, 98 + 8 * math.sin(i)),
                (x - 71, 102),
            )
        a.box("814226", -100, 103, 513, 13)
        for i in range(175):
            x = i * 29 % 480 - 68
            a.path("713c2444", (x + 18, 4 + i % 62), (x, 84 + i % 19), w=1.4)
        a.path("613523", (-70, 113), (401, 113), w=4)
        a.path("fff0b066", (-70, 105), (407, 105), w=2)
        a.path("b3704933", (-100, 519), (322, 519), (97, 649), (-100, 649))
    for i in range(176):
        x, y = i * 127 % 680 - 60, i * 83 % 1050 - 50
        a.path("88432424", (x, y), (x + 6, y - 2, x + 12, y), w=1)
    if setting == "courtyard_dusk":
        a.box(gradient(0, 0, 0, 940, "110e3be0", "28214fac", "211a3ecf"), -200, -200, 940, 1360)
        a.oval("fff0bf", 382, 183, 22)
        a.glow(382, 183, 83, "ffdeac", .37)


def hand(a):
    a.path(
        "713321",
        (-138, 225),
        (-48, 65),
        (-36, 37),
        (-6, -4),
        (6, 1),
        (-14, 45),
        (4, 43),
        (19, 64),
        (6, 97),
        (-9, 106),
        (-56, 242),
    )
    a.path(
        "b7653b",
        (-131, 223),
        (-43, 67),
        (-34, 39),
        (-5, -5),
        (4, 1),
        (-16, 49),
        (7, 49),
        (15, 67),
        (1, 91),
        (-15, 100),
        (-64, 240),
    )
    for x, y in ((0, 0), (9, 51), (5, 66), (-2, 80)):
        a.oval("e39364", x - 2, y + 3, 5, 8)
    for y in (111, 124):
        a.path("ffc457", (-69, y - 13), (-54, y + 7, -16, y + 10), w=7)


def farmer(a, u, clock, walking, grip):
    stride = math.sin(u * math.tau * 2) * (1 if walking else 0)
    a.oval("5a352549", -26, 1, 78, 9)
    for side in (-1, 1):
        x = side * (18 + stride * 20)
        y = min(0, side * math.cos(u * math.tau * 2) * 9) if walking else 0
        a.path("784029", (side * 19, -74), (x, y - 5), (x + 13, y - 3), w=11)
    bob = -abs(stride) * 5
    gx, gy = grip
    gy -= bob
    with a.at(0, bob):
        a.path("743927", (19, -223), (gx * 0.6, gy - 11), (gx, gy - 2), w=15)
        a.box("a63750", -36, -264, 73, 99, 21)
        a.path(
            gradient(-52, 0, 44, 0, "215d55", "329487", "176862"),
            (-29, -189),
            (30, -189),
            (40, -140, 51, -28),
            (-51, -27),
            (-41, -139, -29, -189),
        )
        for x in (-36, -17, 0, 21, 36):
            a.path("114f5066", (x * 0.6, -167), (x, -35), w=3)
        a.path("f8bf54", (-50, -42), (49, -42), w=8)
        a.path("249186", (-31, -259), (37, -181), w=26)
        a.path("f8bf54", (-39, -251), (28, -172), w=5)
        a.box("90452b", -11, -296, 25, 44, 6)
        with a.at(1, -305, 1, 6 + 8 * math.sin(u * math.pi) + (gy + 169) * 0.15):
            a.oval("30212a", -6, -9, 34, 37)
            a.oval("30212a", -34, -3, 15)
            a.path("a65835", (-17, -7), (17, -26), (29, -7), (35, 2), (29, 6), (25, 39, -13, 23))
            a.oval("f8bd56", -12, 7, 5)
            a.oval("351e23", 20, -3, 3, 1 if 0.43 < u < 0.46 else 4)
            a.path("34202a", (12, -10), (18, -14, 25, -11), w=2)
            a.path("662732", (15, 13), (22, 16, 26, 12), w=2)
            a.oval("ac172b", 27, -13, 2)
        ex, ey = gx * 0.33 - 34, -163 + (gy + 169) * 0.35
        a.path("a65835", (-26, -225), (ex, ey), (gx - 14, gy + 3), w=17)
        with a.at(gx, gy + 3, 1, math.degrees(math.atan2(gy + 3 - ey, gx - ex))):
            for x in (-36, -28):
                a.path("f7c45e", (x, -11), (x, 11), w=5)
            a.oval("b56039", -5, 0, 18, 9)


def draw(a, shot, u, clock, *, isolate=False, level=0):
    """Isolation pass removes camera, environment and idle loops for motion checks."""
    move = shot["move"]
    p = ease(u)
    scale = 1 if isolate else 1 + {"push": p, "pull": 1 - p}.get(move, 0) * 0.14
    dx = 0 if isolate or move != "track" else 52 * (0.5 - p)
    dy = 0 if isolate or move != "tilt" else 48 * (0.5 - p)
    if isolate:
        a.box("303030", 0, 0, 540, 960)
    else:
        with a.at(270 + dx * 0.38, 390 + dy * 0.38, 1 + (scale - 1) * 0.55), a.at(-270, -390):
            # Pull focus onto the actors as the camera closes in. Keep technical
            # drawings sharp, and clamp the blur so frame edges stay opaque.
            focus = scale > 1.005 and shot["set"] not in ("cutaway", "workbench")
            if focus:
                sigma = (scale - 1) * 15
                paint = sk.Paint()
                paint.setImageFilter(sk.ImageFilters.Blur(sigma, sigma, sk.TileMode.kClamp))
                a.c.saveLayer(None, paint)
            background(a, shot["set"], clock)
            if focus:
                a.c.restore()
    with a.at(270 + dx, 390 + dy, scale), a.at(-270, -390):
        if isolate or shot["set"] not in ("courtyard", "courtyard_dusk", "workbench"):
            _actors(a, shot, u, clock, isolate, level)
            if not isolate and shot["set"] == "tea_stall":
                tea_stage.counter(a, clock, 0)
            return
        # Reuse the exact posed silhouettes so the prop and both hands share one shadow.
        recorder = sk.PictureRecorder()
        canvas = recorder.beginRecording(sk.Rect.MakeLTRB(-600, -600, 1140, 1560))
        _actors(Art(canvas), shot, u, clock, False, level)
        picture = recorder.finishRecordingAsPicture()
        shadow = sk.Paint()
        shadow.setColorFilter(sk.ColorFilters.Blend(0x64342442, sk.BlendMode.kSrcIn))
        shadow.setImageFilter(sk.ImageFilters.Blur(2, 2))
        with a.at(0, 0):
            if shot["set"] in ("courtyard", "courtyard_dusk"):
                a.c.clipRect(sk.Rect.MakeLTRB(-100, 116, 305, 519))
                a.c.translate(-68, 72)
                a.c.scale(0.96, 0.9)
            else:
                a.c.translate(-9, 12)
            a.c.drawPicture(picture, None, shadow)
        a.c.drawPicture(picture)


def _gear(a, teeth):
    radius = 5*teeth
    rim = "ffbe5d" if teeth == 12 else "70cbd0"
    a.oval("152d3a", 0, 0, radius-8)
    for j in range(teeth):
        with a.at(0, 0, 1, j*360/teeth):
            a.path(rim, (radius-12,-8), (radius+8,-5), (radius+8,5), (radius-12,8))
    a.oval(rim, 0, 0, radius-14, w=9)
    for angle in range(0, 360, 60):
        with a.at(0, 0, 1, angle):
            a.path(rim, (0,0), (radius-16,0), w=9)
    a.oval("fff3cc", 0, 0, 15)
    a.oval("233441", 0, 0, 8)
    a.oval("ff5535", radius-15, 0, 8)
    a.oval("fff8de", radius-15, 0, 8, w=2)


def _actors(a, shot, u, clock, isolate, level):
    for layer in shot["layers"]:
        poses, art = layer["poses"], layer["art"]
        x, y, size, angle = interpolate(poses, u)
        with a.at(x, y, size, angle):
            if art in GEARS:
                _gear(a, GEARS[art])
            elif art == "ink_bus":
                night_ink.bus(a)
            elif art in night_ink.ACTORS:
                talk = level if layer["speaking"] and not isolate else 0
                night_ink.actor(a, art == "ink_passenger", 0 if isolate else clock, talk,
                                0 if isolate else min(1, abs(angle)/12))
            elif art in PROPS:
                CourtyardArt(a.c).prop(art, 0 if isolate else clock)
            elif art in CAST:
                talk = level if layer["speaking"] and not isolate else 0
                tea_stage.actor(a, art == "night_spirit", 0 if isolate else clock, talk, 0, 0)
            elif art == "hand":
                hand(a)
            elif art == "farmer":
                grip = (93, -169)
                if "grip" in layer:
                    hx, hy, *_ = interpolate(layer["grip"], u)
                    delta = (
                        complex(hx - x, hy - y)
                        * complex(math.cos(math.radians(angle)), -math.sin(math.radians(angle)))
                        / size
                    )
                    grip = delta.real, delta.imag
                    if not (36 <= grip[0] <= 118 and -235 <= grip[1] <= -109):
                        raise RejectedOutput("Held prop out of reach")
                farmer(
                    a,
                    0.5 if isolate else u,
                    0 if isolate else clock,
                    abs(poses[0][0] - poses[-1][0]) > 28,
                    grip,
                )
            else:
                for kind, hue, v in parse_art(art):
                    if kind == "E":
                        a.oval(hue, *v)
                    elif kind == "R":
                        a.box(hue, *v)
                    else:
                        coords = v[1:] if kind == "L" else v
                        a.path(hue, *zip(coords[::2], coords[1::2]), w=v[0] if kind == "L" else 0)
