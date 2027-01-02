"""Illustrative lunar close-ups and a top-down synchronous rotation diagram."""

import hashlib
from functools import lru_cache
from math import cos, pi, sin
from pathlib import Path
from random import Random

import skia as sk

from film_art import ease, gradient

LUNAR_QUERIES = ("moon crater closeup", "moon synchronous rotation")
MAP_CREDIT = "NASA/GSFC/Arizona State University, https://svs.gsfc.nasa.gov/4720/"
EARTH_CREDIT = "NASA Apollo 17 crew, AS17-148-22727"
MAPS = {"lunar-face": "fdc5e2a301ad2937dff332b6c922c81588d69ebdbb9b547b94463a5afd539323",
        "blue-marble": "375ca2a0ca7234f1a827de30e219ea6806fa5969c415ce7d5b77ba0a8061f8c2",
        "orbital-sky": "9ee3a188b741aa276cda23d136e7f0618763e9e23ab66dbfc18f8b83679f4dc3"}


@lru_cache(maxsize=3)
def texture(name):
    data = (Path(__file__).parent / "assets" / (name + ".jpg")).read_bytes()
    if hashlib.sha256(data).hexdigest() != MAPS[name]:
        raise ValueError("Unexpected diagram texture: " + name)
    return sk.Image.MakeFromEncoded(data)


def background(a, clock):
    a.c.drawImageRect(texture("orbital-sky"), sk.Rect.MakeXYWH(-35+15*sin(clock*.13), -42, 610, 1085),
                      sk.SamplingOptions(sk.FilterMode.kLinear))
    rng = Random(711)
    for i in range(185):
        x = (rng.uniform(0, 560)+clock*(.4+i%3)) % 560-10
        y = rng.uniform(0, 960)
        if i % 17:
            a.oval("c9e6ff", x, y, .35+.28*(i%3), alpha=.65+.29*sin(i+clock))
        else:
            a.glow(x, y, 11, "72baff", .22)
            a.star(x, y, 2.5+sin(clock+i), "d5faff")


def globe(a, name, r):
    earth = name == "blue-marble"
    hue = "47cfff" if earth else "abceff"
    a.glow(0, 0, r*1.54, hue, .55 if earth else .22)
    with a.at(0, 0):
        a.c.clipPath(sk.Path().addCircle(0, 0, r), True)
        a.c.drawImageRect(texture(name), sk.Rect.MakeXYWH(-r, -r, r*2, r*2),
                          sk.SamplingOptions(sk.FilterMode.kLinear))
        if earth:
            a.box(gradient(-r, -r, r, r, "28c8ff25", "1267b832", "021025e8"), -r, -r, 2*r, 2*r)
    a.oval(gradient(-r, -r, r, r, "f6ffff", hue+"70", hue+"00"), 0, 0, r, w=1.6 if earth else 1)


def marker(a, x, y, radius, clock):
    a.glow(x, y, 5*radius, "ff9b16", .8)
    a.oval("ffdc75", x, y, radius*(1.65+.35*sin(4*clock)), w=1)
    a.oval("291b10", x, y, radius+1.5)
    a.oval("ffda42", x, y, radius)
    a.oval("fffbc0", x-radius*.22, y-radius*.26, radius*.38)


def orbit_pose(turns, synchronous=True):
    phase = -2*pi*turns
    return 170*cos(phase), 170*sin(phase), -360*turns if synchronous else 0


def orbit(a, turns, clock, synchronous=True):
    x, y, angle = orbit_pose(turns, synchronous)
    hue = "55eadd" if synchronous else "ff8758"
    a.oval("b1ddff54", 0, 0, 170, w=1.1)
    for i in range(60):
        with a.at(0, 0, 1, -6*i):
            a.path("a0c6ef88", (177, 0), (187 if i%15 == 0 else 180, 0), w=1)
    if turns:
        a.c.drawArc(sk.Rect.MakeXYWH(-170, -170, 340, 340), 0, -360*turns, False, a.paint(hue, 2.5))
    for i in range(8):
        with a.at(0, 0, 1, -360*turns):
            a.path("ffdf8c", (65+i*8, 0), (69+i*8, 0), w=1.6)
    with a.at(0, 0, 1, 6*sin(clock*.5)):
        globe(a, "blue-marble", 54)
    with a.at(x, y, 1, angle):
        globe(a, "lunar-face", 41)
        marker(a, -31, 0, 6.5, clock)


def lunar_plan(episode):
    """Require explicit direction and cited evidence, never match on a keyword alone."""
    evidence = episode.get("evidence", [])
    plan = []
    for i, scene in enumerate(episode["scenes"]):
        query = scene["visual_query"].strip().casefold()
        shot = None
        if query in LUNAR_QUERIES and "diagram" in scene.get("visual_style", "").casefold():
            ids = scene.get("evidence_ids", [])
            if ids and all(type(n) is int and 0 <= n < len(evidence) for n in ids):
                notes = " ".join(evidence[n]["note"].casefold() for n in ids)
                if "moon" in notes and (
                    query == LUNAR_QUERIES[0] or ("earth" in notes and "synchronous rotation" in notes)
                ):
                    shot = {"diagram": query, "index": i}
        plan.append([(shot, scene["narration"])])
    return plan if any(group[0][0] for group in plan) else None


def diagram(a, shot, u, clock, inset=False):
    background(a, clock)
    if shot["diagram"] == LUNAR_QUERIES[0]:
        with a.at(254+18*sin(.55*clock), 375 if inset else 424, .82 if inset else 1):
            globe(a, "lunar-face", 161+63*ease(u))
        return
    with a.at(258, 373 if inset else 414, .76 if inset else 1):
        orbit(a, u, clock)
