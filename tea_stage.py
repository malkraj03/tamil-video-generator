"""Original midnight tea stall and speech-reactive character rigs for vertical animation."""
from functools import lru_cache
from math import cos, pi, sin
from pathlib import Path
from random import Random

import numpy as np
import skia as sk
from PIL import Image, ImageDraw, ImageFont

from film_art import ease, gradient

ROOT = Path(__file__).resolve().parent


@lru_cache(maxsize=96)
def lettering(line, size, hue="fff3cb"):
    font = ImageFont.truetype(str(ROOT / "assets/fonts/NotoSansTamil.ttf"), 2*size)
    font.set_variation_by_axes([740, 93])
    image = Image.new("RGBA", (int(font.getlength(line))+22, 4*size))
    ImageDraw.Draw(image).text((image.width/2, 2*size), line, font=font, anchor="mm", fill="#"+hue)
    return sk.Image.fromarray(np.array(image), colorType=sk.ColorType.kRGBA_8888_ColorType)


def label(a, text, x, y, size, hue="fff3cb", limit=430):
    im = lettering(text, size, hue)
    w = im.width()/2
    if w > limit:
        raise ValueError("Oversize text: "+text)
    a.c.drawImageRect(im, sk.Rect.MakeXYWH(x-w/2, y-size, w, size*2), sk.SamplingOptions(sk.FilterMode.kLinear))


def stall(a, t):
    a.box(gradient(0, 30, 0, 630, "080d23", "1c3960", "207789"), -470, -500, 1500, 1800)
    rng = Random(44)
    for _ in range(62):
        a.star(rng.randrange(225, 630), rng.randrange(65, 390), 1.55+.8*cos(t*2+_))
    a.glow(415, 185, 120, "76efff", .42)
    a.oval("fff4c9", 415, 185, 33)
    for i in range(2):
        a.path("0d1830", (207, 61+i*11), (373, 216+i*7, 610, 100+i*30), w=2)
    for x in range(36, 750, 122):
        y = 365+rng.randrange(-27, 49)
        a.box("172940", x, y, 126, 270)
        a.path("13223b", (x-13, y), (x+24, y-47), (x+100, y-47), (x+136, y))
        for j in range(7):
            a.path("384356", (x+j*18, y-4), (x+25+j*12, y-44), w=3)
        for j in range(3):
            a.box("ec9555", x+11+j*11, y+24, 8, 22)
        a.box("0e2035", x+68, y+24, 31, 110)
    for x, y in ((516, 253), (350, 312)):
        a.path("0c2131", (x-22, 504), (x+37, 410, x, y), w=12)
        for j in range(9):
            with a.at(x, y, .94 if x>400 else .56, j*34-137+2*sin(t*2+j)):
                a.path("0b2030", (0, 0), (24, -39, 117, -41, 122, 19), (88, -14, 32, -1, 0, 0))
                for k in range(5):
                    a.path("0b2030", (19+k*16, -9), (30+k*16, 8+k), w=4)
    a.box(gradient(0, 496, 0, 900, "233448", "10142a"), -450, 496, 1400, 760)
    a.box(gradient(0, 170, 330, 435, "ed8645", "9d4238", "432439"), -275, 177, 589, 425)
    a.box("311e32", -60, 274, 329, 301)
    for j in range(3):
        for i in range(7):
            x, y = i*43-22, 288+j*83
            a.box("d28651", x, y, 33, 61, 8)
            a.box("643037", x+3, y+11, 27, 48, 5)
            for k in range(5):
                a.oval("e49c53", x+16, y+55-k*8, 11, 4)
            a.box("fff4b291", x+5, y+5, 4, 42, 2)
            a.box("d55736", x-1, y-2, 35, 8, 2)
        a.box("82453d", -70, y+61, 357, 7)
    a.box("281b2d", 292, 180, 22, 400)
    a.box("de8050", 293, 183, 4, 383)
    a.box("231b30", -160, -160, 497, 356)
    a.box("7e2929", -92, 102, 413, 86, 6)
    a.box("ffd280", -90, 106, 405, 78, 5, w=2)
    label(a, "நிலா டீ கடை", 156, 143, 32)
    for i in range(13):
        a.box("ad3a33" if i%2 else "ffbb63", -78+i*32, 194, 32, 35, 10)
    a.box("5a2531", -110, 186, 451, 12)
    a.box("1b1729", 266, 216, 3, 61)
    a.oval("fff0a9", 267, 287, 8, 15)
    a.path("512733", (242, 282), (260, 266), (276, 266), (292, 282))
    a.glow(267, 295, 113, "ffb33c", .78)
    a.glow(158, 388, 179, "ff9836", .31)


def actor(a, spirit, t, talk, surprise, tilt):
    if spirit:
        a.glow(0, 41, 315, "52fff6", .66)
        tint = sk.Paint()
        tint.setColorFilter(sk.ColorFilters.Matrix([
            .13, .28, .17, 0, .015, .55, .46, .08, 0, .105,
            .46, .58, .25, 0, .22, 0, 0, 0, .96, 0]))
        a.c.saveLayer(None, tint)
    with a.at(0, 0, 1, flip=spirit):
        a.person(t % 12, older=not spirit, look=12-4*sin(2*t), down=3*sin(4*t),
                 talk=talk, shock=surprise, tilt=tilt+talk*3, loose_scarf=False)
    if spirit:
        a.c.restore()
        for i in range(16):
            u = (t*.26+i*.17)%1
            a.oval("affffa", 195*sin(i*26+u), 285-540*u, 1+i%4, alpha=.7*sin(pi*u))


def glass(a, t):
    a.oval("2114279e", 0, 2, 36, 6)
    a.path("ffeed3", (-24, -63), (24, -63), (17, 0), (-17, 0))
    a.path(gradient(-20, 0, 20, 0, "82342c", "e88736", "70202a"),
           (-21, -53), (21, -53), (15, -5), (-15, -5))
    a.oval("fdb260", 0, -53, 21, 5)
    a.oval("fff0d0", 0, -63, 24, 5, w=2)
    a.path("ffffffaa", (-16, -57), (-11, -11), w=4)
    for j in range(3):
        x = j*9-9
        dx = 9*sin(t*3+j)
        a.path("ffeba981", (x, -69), (x+dx, -83, x-2*dx, -96, x+dx, -112-j*3), w=2)


def counter(a, t, lift):
    a.box("45223a", -280, 580, 700, 510)
    for i in range(15):
        a.box("81372e", -200+44*i, 593, 42, 300)
    a.box(gradient(0, 542, 0, 624, "d79551", "713234"), -258, 540, 686, 76, 7)
    a.box("ffc162", -258, 606, 685, 4)
    a.box(gradient(0, 490, 85, 490, "343449", "f3b86e", "6b5060", "412136"), -45, 467, 132, 107, 16)
    a.oval("2e2331", 22, 469, 65, 15)
    a.oval("d49751", 22, 463, 57, 13)
    a.box("412235", 13, 443, 18, 22, 5)
    a.path("7f5250", (80, 519), (108, 527, 98, 490, 126, 504), w=14)
    a.path("ffd49b", (86, 515), (106, 518, 99, 486, 124, 500), w=3)
    a.oval("522736", 244, 579, 49, 8)
    with a.at(244, 576-60*lift):
        glass(a, t)
    for j in range(3):
        a.box("52223b", 215+j*21, 636, 10, 236, 5)


def compose(a, index, t, u, level, visitor):
    # Keep screen direction fixed in both singles. The bell-like glass clink motivates the insert.
    views = [(151, 384, 1.77), (275, 409, 1), (410, 365, 1.72), (154, 381, 1.36),
             (224, 483, 2.1), (413, 366, 1.54), (146, 368, 2), (408, 376, 1.8),
             (280, 411, 1.05), (423, 358, 1.58), (136, 387, 1.58), (408, 388, 1.41),
             (156, 376, 1.88), (273, 413, 1), (420, 367, 1.85)]
    x, y, size = views[index]
    if index == 0:
        size -= .71*ease(u)
        x += 110*ease(u)
    if index == 14:
        size += .53*ease((u-.36)*2.8)
    with a.at(270, 404, size*(1+.055*ease(u))), a.at(-x, -y):
        stall(a, t)
        shock = index in (0, 6, 14)
        with a.at(143+9*sin(t*2.7)-18*shock*sin(pi*u), 378+5*cos(4*t), .58):
            actor(a, False, t, 0 if visitor else level, .93 if shock else .1, -5 if shock else 3)
        with a.at(414+7*sin(t*2)-19*(index == 14)*ease(u), 354+10*cos(t*2.7), .55):
            actor(a, True, t+2.4, level if visitor else 0, .85 if index in (7, 13, 14) else .2,
                  8*sin(pi*u)-4)
        counter(a, t, sin(pi*u)**2 if index == 4 else 0)
        if index in (8, 9, 11):
            with a.at(311+34*sin(4*u), 470+8*cos(t*3), .86, -6+8*sin(t*4)):
                if index == 8:
                    a.box("285653", -55, -27, 110, 54, 4)
                    a.box("83d9ae", -52, -24, 104, 48, 4)
                    a.oval("e7f7b4", 0, 0, 23)
                    label(a, "50", 0, 0, 22, "173438")
                else:
                    a.oval("f2c15a", 0, 0, 35)
                    label(a, "40?", 0, 0, 22, "462136")
    a.box(gradient(0, 546, 0, 905, "080d1f00", "080d1fed", "080d1f"), 0, 546, 540, 414)
    a.box(gradient(0, 0, 0, 155, "080c20ef", "080c2000"), 0, 0, 540, 160)
