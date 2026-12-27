"""Illustrative lunar close-ups and a top-down synchronous rotation diagram."""

from math import cos, pi, sin

import skia as sk

from film_art import gradient

LUNAR_QUERIES = ("moon crater closeup", "moon synchronous rotation")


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


def moon(a, radius):
    with a.at(0, 0, radius / 100):
        a.oval(gradient(-79, -61, 78, 59, "fff9da", "aec5d6", "6b7b9e", "343655"), 0, 0, 100)
        for x, y, r in (
            (-42, -43, 23),
            (20, -51, 14),
            (53, -30, 26),
            (-69, 21, 13),
            (43, 32, 18),
            (-8, 58, 12),
            (-13, 6, 27),
            (10, -23, 7),
        ):
            a.oval("fffad779", x, y + 2, r)
            a.oval("4c567992", x, y, r)
            a.oval("6673979e", x + 1, y + 2, r * 0.74)
        a.oval("fff5cf", 0, 0, 100, w=1.3)


def diagram(a, shot, u, clock, inset=False):
    a.box(gradient(30, 0, 470, 930, "080e2a", "192a59", "101128", "040819"), 0, 0, 540, 960)
    a.glow(90, 368, 440, "355baa", 0.58)
    for i in range(128):
        x = (i * 173.2 + clock * (1 + i % 3)) % 550
        y = (i * 257.1) % 964
        if i % 17:
            a.oval("ccedff", x, y, 0.45 + i % 3 * 0.35, alpha=0.68 + 0.27 * sin(i + clock))
        else:
            a.star(x, y, 4 + 2 * sin(clock + i), "b6ffff")
    with a.at(73, 99, .72) if inset else a.at(0, 0):
        _subject(a, shot, u, clock)


def _subject(a, shot, u, clock):
    if shot["diagram"] == LUNAR_QUERIES[0]:
        with a.at(265 + 44 * sin(clock * 0.74), 421, 1, shot["index"] * 16):
            a.glow(0, 0, 290, "83ccff", 0.8)
            moon(a, 165 + 58 * u)
        return
    # Both angles advance together: the gold marker always faces Earth.
    with a.at(260, 383):
        a.oval("83e5fe8a", 0, 0, 175, w=1.5)
        for i in range(4):
            a.oval("b4d6ff", 175 * cos(i * pi / 2), 175 * sin(i * pi / 2), 3)
        a.glow(0, 0, 126, "30d6ff", 0.83)
        a.oval(gradient(-52, -35, 52, 38, "94f4ff", "078ccb", "06357a"), 0, 0, 65)
        with a.at(0, 0, 1, clock * 32):
            a.c.clipPath(sk.Path().addCircle(0, 0, 64), True)
            a.path("4ad8ad", (-49, -63), (23, -47), (5, -25), (-29, -29), (-33, -8), (-74, -9))
            a.path("47ba99", (31, -31), (66, -12), (53, 47), (12, 24), (10, -6))
            a.path("1eac90", (-64, 19), (-31, 8), (-7, 23), (-26, 55), (-54, 36))
        a.oval("bcf9ff", 0, 0, 65, w=2)
        with a.at(0, 0, 1, shot["index"] * 73 - 360 * u):
            for x in range(74, 132, 11):
                a.path("ffdc7a", (x, 0), (x + 5, 0), w=2.5)
            with a.at(175, 0):
                moon(a, 37)
                a.glow(-30, 0, 23, "ff9d1a")
                a.oval("301833", -30, 0, 8)
                a.oval("ffdd52", -30, 0, 6)
