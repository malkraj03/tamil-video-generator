"""Original comic figures and layered village street, in 540x960 shot coordinates."""
from math import cos, pi, sin
from random import Random

from film_art import gradient

INK = "10172a"
AURA = "98f5ff"
ACTORS = ("ink_driver", "ink_passenger")
BRIEF = """
For illustrated human comedy or folk horror, prefer set moon_lane: tiled roofs, moonlight,
amber lamps, dark ink contours. Cut from a wide two-shot to a held reaction, then the payoff.
Optional named art: ink_bus (red local bus facing right, 390x236, centre pivot),
ink_driver (mature male driver in khaki, faces right), ink_passenger (spectral woman in a
blue sari, faces left). Use the actors ONLY for these exact fictional roles, not every story.
For each actor set layer name to the exact cast name in characters; reuse it across shots.
Face pivot between eyes, height from y-92 to y+255 at scale 1. Two-shot: x145 and 380,
y310, scale .82. Reaction: scale 1.65, y325. Animate the listener too, without moving the lips.
No ghosts in factual scenes. Do not copy existing characters or reuse the same joke.
"""


def lane(a, t):
    rng = Random(73)
    a.box(gradient(0, 0, 0, 650, "081228", "1e4670", "af8090"), -200, -200, 940, 1360)
    for _ in range(105):
        a.oval("effcff", rng.randrange(540), rng.randrange(360), rng.uniform(.3, 1.35),
               alpha=.65+.3*sin(t+rng.random()*9))
    a.glow(389, 147, 144, "95deff", .6)
    a.oval("fff8d9", 389, 147, 41)
    for i in range(6):
        a.oval("42739955", 377+23*cos(i*4), 143+23*sin(i*4), 5+i)
    for j in range(11):
        x = (j*91+t*4)%800-130
        a.oval("91abc42b", x, 115+j*13, 104, 5+j%5)
    for i in range(45):
        a.oval("173449", i*17-70, 348+31*sin(i*.29), rng.randint(24, 48), rng.randint(35, 73))
    for x, y, s in [(86, 410, 1.15), (477, 402, .96), (208, 425, .62)]:
        with a.at(x, y, s):
            a.path(INK, (-4, 0), (-35, -120, 0, -253), w=12)
            for j in range(8):
                with a.at(0, -253, 1, -42+j*25+3*sin(t*1.7+j)):
                    a.path("102736", (0, 0), (36, -60, 94, -34, 110, 12),
                           (84, -10), (78, -21), (78, -11), (57, -18), (50, -28),
                           (50, -17), (24, -15), (19, -22), (18, -11))
    a.box(gradient(0, 443, 0, 905, "48546a", "22263b", "101326"), -200, 429, 940, 800)
    for side in (-1, 1):
        with a.at(270, 430, 1, flip=side < 0):
            a.path("514b54", (0, 0), (550, 0), (550, 666))
            for j in range(4):
                with a.at(42+83*j, 9+j*32, .45+j*.2):
                    a.box("2e3851", 0, -124, 155, 126, 2)
                    a.box("48526a", 3, -112, 142, 83)
                    a.box("1c263b", 28, -96, 46, 97)
                    a.box("ffb652", 95, -84, 33, 39)
                    a.box(INK, 109, -84, 4, 40)
                    a.glow(111, -65, 77, "ff9f37", .46)
                    a.path(INK, (-18, -108), (24, -169), (140, -169), (178, -108))
                    for k in range(13):
                        a.path("704954" if k%2 else "523648", (27+9*k, -165), (-9+14*k, -114), w=9)
                    a.path(INK, (-18, -108), (178, -108), w=5)
    for i in range(180):
        a.oval("11172b55", rng.randrange(540), rng.randrange(470, 920), rng.uniform(2, 15), 1)
    for x, y in [(62, 190), (201, 337)]:
        a.path(INK, (x, 503), (x, y), (x+53, y+8), w=7)
        a.path(INK, (x, y+7), (x+445, y+98, 650, y-10), w=2)
        a.glow(x+49, y+16, 90, "ff9b40", .74)
        a.oval("fff3a4", x+49, y+16, 14, 5)
    for j in range(28):
        a.oval("ffd688", (j*97+11*t)%540, 360+157*sin(j*7+.4*t), 1.5, alpha=.5+.49*sin(j+t*3))


def bus(a, door=0):
    a.oval("090f21ab", 0, 107, 204, 18)
    a.box(INK, -195, -118, 390, 212, 23)
    a.box(gradient(0, -115, 0, 90, "ffd593", "e1b477", "c83932", "732338"), -190, -113, 380, 198, 19)
    a.box("ffe4ab", -189, 5, 378, 9)
    for x in range(-180, 170, 60):
        a.box(INK, x, -86, 56, 80, 6)
        a.box(gradient(0, -85, 0, -10, "4d8296", "102235"), x+4, -82, 48, 72, 3)
        a.path("c6edff55", (x+8, -44), (x+39, -79), w=6)
    for x in (-121, 109):
        for r, c in [(38, INK), (23, "5f6372"), (18, "272a38"), (10, "b5ae91")]:
            a.oval(c, x, 80, r)
    a.oval("fff7be", 182, 49, 10, 14)
    a.glow(188, 49, 105, "ffcf72")
    a.box(INK, -1, -87, 68, 167, 4)
    a.box("ffce82", 3, -83, 60, 158)
    for y in (49, 60, 71):
        a.box("78422a", 3, y, 60, 4)
    for side in (-1, 1):
        x = 33+side*15*(1+door)
        a.box("91342c", x-15*(1-door), -83, 30*(1-door), 158)
        a.box("253950", x-11*(1-door), -79, 22*(1-door), 70)


def actor(a, ghost, t, talk, surprise, *, living=False):
    edge, skin, coat = (AURA, "bcecff", "37739a") if ghost else (INK, "c7784a", "b18958")
    if ghost:
        a.glow(0, 65, 213, "51dcff", .74)
        for j in range(20):
            v = (t*.33+j*.16)%1
            a.oval(AURA, 106*sin(j*15+v), 260-340*v, 1+j%3, alpha=sin(pi*v))
    woman = ghost or living
    if living:
        coat = "85395c"
    with a.at(0, 4*sin(t*3) if ghost else 0, flip=woman):
        if woman:
            a.path("173757", (-68, -44), (-91, 89, -168, 140, -74, 195),
                   (-58, 166, 22, 151, 55, -8))
            for j in range(5):
                a.path("5fb8d6", (-63+j*7, 6), (-80, 84, -143+7*j, 124, -82+j*7, 163), w=2)
        a.box(skin, -23, 35, 46, 70, 12)
        hem = 241+10*sin(3*t)
        body = [(-99, 232), (-92, 99, -68, 93, -22, 74), (0, 99, 25, 75),
                (79, 88, 92, 117, 100, 232)]
        body += [(45, hem+27, -36, hem-33, -99, 232)] if ghost else [(-99, 232)]
        a.path(coat, *body)
        a.path(edge, *body, w=4)
        if woman:
            a.path("85dff8" if ghost else "ffb15f", (-52, 89), (66, 218), w=31)
            a.path("e1ffff", (-62, 101), (54, 226), w=4)
        else:
            a.path(INK, (-36, 80), (0, 120), (38, 81), w=5)
            a.path("684331", (0, 117), (0, 227), w=3)
            a.box("835f43", -70, 140, 51, 51, 6)
            a.box("e5b566", -70, 140, 51, 13, 3)
            for j in range(3):
                a.oval(INK, 4, 135+j*36, 3)
        with a.at(0, -6*surprise, 1, 3*sin(2*t)-8*surprise):
            a.oval(edge, 0, -6, 72, 84)
            a.oval(skin, 0, -4, 68, 79)
            a.oval("18324e" if ghost else INK, -8, -53, 68, 40)
            a.oval(skin, 7, -15, 59, 46)
            a.oval(edge, -66, 11, 15, 21)
            a.oval(skin, -65, 11, 11, 16)
            if woman:
                a.oval("24669b" if ghost else "981f35", 13, -33, 5)
                a.oval("ffeca3", -66, 30, 7)
            else:
                a.path(INK, (-61, -54), (-36, -17, 23, -74, 64, -36), w=14)
                a.path("cccbc2", (-61, -33), (-53, -13), w=7)
            for x in (-20, 42):
                h = (16+7*surprise)*min(1, .06+abs((t+.3)%3.4-1.7)*16)
                a.oval(INK, x, 0, 20, h+2)
                a.oval("fffcee", x, 0, 18, h)
                a.oval(INK, x+7+2*sin(t*3), 0, 8, h*.74)
                a.oval("ffffff", x+9, -h*.32, 2.8)
                y = -23-12*surprise
                a.path(INK, (x-16, y), (x, y-10, x+14, y-1), w=5)
            a.path("396584" if ghost else "87442f", (15, 4), (24, 19), (13, 20), w=3)
            if not woman:
                a.path(INK, (-27, 37), (-8, 17, 9, 24, 15, 28), (29, 21, 45, 29, 52, 38),
                       (12, 33), (-27, 37))
            if talk or surprise>.55:
                a.oval("411d32", 14, 46, 13, 4+11*talk+4*surprise)
                a.oval("ff9996", 14, 48+6*talk, 8, 2+3*talk)
            else:
                a.path("552137", (-1, 42), (12, 54, 32, 39), w=3)
