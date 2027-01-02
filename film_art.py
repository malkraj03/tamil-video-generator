"""Original vector puppets and scenery for The Third Bell's motion preview."""

from contextlib import contextmanager
from functools import lru_cache
from math import cos, exp, sin

import skia as sk

INK = "110f24"
GOLD = "ffb74e"
LIT = "fff2b1"


@lru_cache(maxsize=512)
def color(code):
    return int((code[6:] or "ff") + code[:6], 16)


def gradient(x, y, u, v, *colors):
    return sk.GradientShader.MakeLinear([(x, y), (u, v)], list(map(color, colors)))


def ease(u):
    u = min(1, max(0, u))
    return u * u * (3 - 2 * u)


class Art:
    def __init__(self, canvas):
        self.c = canvas

    @contextmanager
    def at(self, x, y, scale=1, angle=0, flip=False):
        self.c.save()
        self.c.translate(x, y)
        self.c.rotate(angle)
        self.c.scale(-scale if flip else scale, scale)
        try:
            yield
        finally:
            self.c.restore()

    def paint(self, fill, w=0, alpha=1):
        p = sk.Paint(AntiAlias=True)
        if isinstance(fill, str):
            p.setColor(color(fill))
        else:
            p.setShader(fill)
        if alpha != 1:
            p.setAlphaf(alpha * p.getAlphaf())
        if w:
            p.setStyle(sk.Paint.kStroke_Style)
            p.setStrokeWidth(w)
            p.setStrokeCap(sk.Paint.kRound_Cap)
            p.setStrokeJoin(sk.Paint.kRound_Join)
        return p

    def path(self, fill, start, *segments, w=0, alpha=1):
        p = sk.Path().moveTo(*start)
        for s in segments:
            if len(s) == 2:
                p.lineTo(*s)
            elif len(s) == 4:
                p.quadTo(*s)
            else:
                p.cubicTo(*s)
        self.c.drawPath(p, self.paint(fill, w, alpha))
        return p

    def oval(self, fill, x, y, rx, ry=None, w=0, alpha=1):
        ry = rx if ry is None else ry
        box = sk.Rect.MakeXYWH(x - rx, y - ry, 2 * rx, 2 * ry)
        self.c.drawOval(box, self.paint(fill, w, alpha))

    def box(self, fill, x, y, width, height, r=0, w=0):
        self.c.drawRoundRect(sk.Rect.MakeXYWH(x, y, width, height), r, r, self.paint(fill, w))

    def glow(self, x, y, r, hue, strength=1):
        shader = sk.GradientShader.MakeRadial((x, y), r, [color(hue), color(hue + "44"), color(hue + "00")])
        self.oval(shader, x, y, r, alpha=strength)

    def star(self, x, y, r, hue=LIT):
        with self.at(x, y, r):
            self.path(
                hue,
                (0, -1),
                (0.05, -0.1, 0.75, 0),
                (0.05, 0.1, 0, 1),
                (-0.05, 0.1, -0.75, 0),
                (-0.05, -0.1, 0, -1),
            )

    def theatre(self, t, light=1, seats=True):
        self.box(gradient(0, 0, 0, 940, "070f28", "153f57", "0b192f", "090819"), -500, -500, 1540, 2000)
        self.glow(276, 264, 525, "249fab", 0.46)
        for x in range(-280, 900, 142):
            for j, hue in enumerate(("09132b", "235065", "0c263d")):
                self.box(hue, x + 6 * j, 38 + 9 * j, 121 - 12 * j, 480, 55 - 6 * j)
            for i in range(4):
                self.box("34828b60", x + 26 + 22 * i, 120, 3, 320)
            self.box("427585", x + 14, 132, 94, 3)
            for i in range(17):
                xx = x + 19 + (i * 31) % 83
                y = 139 + (i * 77 + t * 290) % 235
                self.path("74dfef74", (xx, y), (xx - 6, y + 23), w=1.4)
        for i in range(4):
            self.path(
                ("190e29", "793148", "c26c4a", "281732")[i],
                (-400, 530 + i * 9),
                (270, 260 + i * 9, 940, 530 + i * 9),
                w=11,
            )
        for i in range(-8, 25):
            x = i * 31
            y = 398 + (0.0003 * (x - 270) ** 2)
            self.oval("ff8e3d", x, y, 3.6, alpha=light)
            self.glow(x, y, 24, "ffa443", 0.44 * light)
        if seats:
            for j in range(5):
                y = 484 + j * 88
                for i in range(-3, 9):
                    with self.at((i - 0.5 * (j % 2)) * 110, y + 10 * sin(i), 0.66 + j * 0.107):
                        self.seat(False)
        for side in (False, True):
            with self.at(540 if side else 0, 0, 1, 0, side):
                for i in range(5):
                    x = 126 - i * 27
                    self.path(
                        gradient(0, 0, 100, 389, "42102c", "9d2443", "42102c", "170f25"),
                        (-400, -260),
                        (x + 110, -260),
                        (x + 63, 34, x + 45, 167, x - 90 + 9 * sin(t), 410),
                        (x - 38, 756),
                        (x + 22, 1045),
                        (-400, 1045),
                    )
                    self.path("ff84623a", (x + 67, -70), (x + 18, 265, x - 85, 401), w=4)
        self.glow(465, 203, 318, "ff7421", light * 0.9)
        self.path(
            gradient(470, 190, 80, 850, "fff6b8a0", "ff975500"),
            (449, 189),
            (494, 201),
            (367, 1000),
            (-425, 750),
            alpha=light * 0.76,
        )
        self.oval(LIT, 470, 199, 13, alpha=light)
        self.glow(470, 199, 97, "fff19c", light)

    def seat(self, focus):
        self.box(
            gradient(
                0,
                -100,
                0,
                115,
                *(("ffb05b", "ca4135", "681b36") if focus else ("374568", "222442", "110e26")),
            ),
            -64,
            -92,
            128,
            181,
            31,
        )
        self.box("fdaf6c" if focus else "606083", -56, -85, 112, 155, 25, 2)
        for i in range(-2, 3):
            self.path("300b274c", (19 * i, -74), (19 * i, 35), w=3)
            self.oval("fff19d" if focus else "636485", 19 * i, -35, 2.5)
        self.box("260d25", -67, 38, 134, 47, 14)
        self.box("e8613b" if focus else "414461", -64, 36, 128, 26, 10)
        for x in (-76, 56):
            self.box("100b21", x, 20, 20, 97, 8)
            self.box("eba151" if focus else "564061", x, 17, 20, 22, 6)

    def eye(self, x, y, blink, dx, dy, older, side):
        with self.at(x, y, 0.86 if older else 1, side * 4, side < 0):
            self.path("703731", (-37, 24), (3, 43, 35, 14), w=2)
            self.c.save()
            self.c.scale(1, max(0.03, 1 - blink) * (0.8 if older else 1))
            shape = self.path("ffebc9", (-39, 4), (-23, -30, 17, -34, 41, -9), (34, 27, -14, 34, -39, 4))
            self.c.save()
            self.c.clipPath(shape, True)
            xx = side * dx
            self.oval(INK, xx, dy, 21, 24)
            self.oval(gradient(0, -11, 0, 21, "271126", "9c4925", "ffc153"), xx, dy, 18, 21)
            self.oval("100e20", xx, dy - 2, 13, 17)
            self.path("290e3048", (-43, -38), (44, -38), (43, -4), (0, -14, -42, 11))
            self.oval("fff8e3", xx + side * 6, dy - 7, 5.6)
            self.oval("ffe093", xx - side * 7, dy + 8, 2.2)
            self.c.restore()
            self.path(INK, (-39, 5), (-23, -31, 17, -35, 42, -9), w=5)
            if not older:
                self.path(INK, (19, -19), (39, -12, 53, -22), (48, -6, 33, 0))
            self.c.restore()

    def person(self, t, older=False, look=0, down=0, talk=0, shock=0, tilt=0, *, loose_scarf=True):
        """Local origin is between the eyes; rotate the head separately from the torso."""
        ink = INK
        skin = gradient(-130, -70, 94, 100, "ffba71", "e6814d", "b94c35", "642739")
        if older:
            skin = gradient(-130, -44, 135, 50, "ed975b", "ae5039", "783037", "402035")
        breath = 3 * sin(t * 3)
        if not older:
            self.path(ink, (-145, 16), (-195, 187, -94, 194, -180, 364), (78, 296), (188, 71, 103, -62))
            for i in range(8):
                x = -127 - 17 * sin(0.5 * i + 2 * t)
                self.oval("24152b", x, 140 + i * 40, 43, 54)
                self.path("523149", (x - 32, 119 + i * 40), (x - 48, 157 + i * 40, x + 15, 173 + i * 40), w=6)
        self.path(skin, (-57, 69), (-70, 173), (-126, 205), (0, 325), (120, 191), (57, 156), (54, 68))
        self.path("702539", (-57, 83), (56, 88), (56, 132), (1, 187, -65, 166))
        with self.at(0, breath):
            fabric = gradient(
                -191,
                186,
                152,
                331,
                *(
                    ("ffc073", "91857a", "425569", "172139")
                    if older
                    else ("ffbe40", "f47725", "ac2830", "421c38")
                ),
            )
            self.path(
                fabric,
                (-297, 651),
                (-242, 229, -236, 230, -80, 165),
                (-26, 240, 49, 230, 71, 165),
                (230, 212, 232, 228, 284, 650),
            )
            self.path(LIT, (-249, 338), (-213, 204, -222, 233, -78, 167), w=4)
            if older:
                for side in (-1, 1):
                    with self.at(0, 0, 1, 0, side < 0):
                        self.path("18273c", (0, 263), (81, 170), (135, 227), (48, 209))
                        self.path("96a599", (0, 255), (69, 145), (124, 212), (61, 199))
                self.path("243247", (0, 246), (-2, 610), w=6)
                for i in range(4):
                    self.oval("ad9677", 8, 290 + i * 83, 5)
            else:
                for i in range(4):
                    y = 225 + i * 64
                    for x in (-189, -122, 70, 137):
                        self.star(x, y, 9, "ffcf66")
                self.path(GOLD, (-65, 159), (-21, 314, 67, 161), w=3)
                self.oval(LIT, -4, 235, 8, 11)
                # The wind pulls the end of the scarf behind her shoulder.
                if loose_scarf:
                    self.path(
                        "a32c49",
                        (74, 199),
                        (201, 220, 251, 106 + sin(t * 3) * 31, 450, 171),
                        (439, 251),
                        (227, 175 + cos(t * 3) * 59, 226, 372, 70, 265),
                    )
                self.path(
                    gradient(100, 188, 154, 441, "ff4c48", "b51f44", "571d42"),
                    (60, 161),
                    (178, 184),
                    (121, 231, -34, 456, -228, 507),
                    (-240, 369),
                    (-82, 362, 39, 249, 60, 161),
                )
                self.path("ffb54d", (160, 184), (79, 322, -46, 425, -220, 486), w=6)
                self.path("ff8962", (72, 175), (38, 259, -77, 375, -218, 385), w=4)
        with self.at(0, breath + down * 0.55, 1, tilt + 1.6 * sin(2 * t)):
            self.oval(ink, -9, -39, 151, 178)
            if not older:
                self.oval(ink, -108, -130, 74, 82)
                for i in range(8):
                    self.oval("ffe5b3", -148 + 14 * sin(i), -115 + 14 * i, 11)
            self.oval("a34137", -123, 20, 30, 45)
            self.oval("833038", 120, 14, 23, 40)
            self.path("f79255", (-142, 20), (-134, -14, -110, 26), w=6)
            self.path(
                skin,
                (-118, -87),
                (-99, -174, 92, -165, 119, -80),
                (142, 27, 99, 111, 36, 139),
                (13, 152, -15, 144, -40, 130),
                (-113, 98, -136, 4, -118, -87),
            )
            self.path("ffce78", (-119, -79), (-130, 55, -82, 109, -35, 132), (-107, 110, -146, 9, -119, -79))
            self.path("4ce0d99c", (114, -82), (144, 23, 96, 115, 36, 139), (100, 93, 124, 15, 114, -82))
            self.glow(-68, 44, 49, "ff6845", 0.58)
            self.path("893137", (7, 0), (3, 37, -5, 41), (14, 54, 26, 41), (16, 42, 11, 33))
            self.path("ffba76", (6, 12), (1, 34, -4, 38), w=3)
            blink = max(exp(-(((t - a) / 0.069) ** 2)) for a in (1.22, 3.55, 6.8, 8.9, 12.5))
            for s in (-1, 1):
                self.eye(57 * s + 3, 2, blink, look, down, older, s)
                h = -45 - 13 * shock + 3 * sin(t * 4 + s)
                self.path(
                    ink,
                    (s * 17, h + 8 - 17 * shock),
                    (s * 47, h - 19, s * 101, h + 5 + 10 * shock),
                    (s * 69, h - 2, s * 20, h + 15 - 17 * shock),
                )
            if not older:
                self.oval("98142f", 3, -57, 7)
                self.oval("ff9057", 1, -60, 2)
                self.oval("ffe28a", -5, 45, 4)
                with self.at(-128, 57, 1, 6 * sin(t * 4) - tilt):
                    self.oval(LIT, 0, 0, 8)
                    self.oval(GOLD, 0, 17, 9, 16, w=4)
                    self.path(GOLD, (-20, 41), (0, 2, 20, 41))
                    for i in (-1, 0, 1):
                        self.oval(LIT, i * 13, 44, 4)
            mouth = talk * (10 + 6 * sin(29 * t) + 4 * sin(13 * t)) + shock * 5
            self.path("742034", (-23, 83), (3, 70, 32, 80), (9, 94 + mouth, -23, 83))
            self.path("391329", (-22, 82), (9, 76, 31, 80), (8, 81 + mouth * 1.55, -22, 82))
            if mouth > 7:
                self.path("ffb49b", (-9, 81), (8, 79, 20, 81), (5, 87, -9, 81))
            self.path("ff9d72", (-8, 94 + mouth * 0.52), (4, 98 + mouth * 0.52, 15, 93 + mouth * 0.52), w=3)
            if older:
                self.path(
                    "3b2030",
                    (-114, 35),
                    (-66, 100, -16, 115),
                    (28, 98, 54, 111),
                    (106, 64, 115, 19),
                    (105, 131, 25, 153),
                    (-95, 150, -114, 35),
                )
                for i in range(17):
                    x = -75 + i * 10
                    y = 124 - 0.005 * x * x
                    self.path("95838288", (x, y), (x + 3, y + 8), w=2)
                self.path(
                    INK,
                    (-64, 90),
                    (-39, 60, -4, 55, 9, 63),
                    (39, 50, 62, 81, 76, 86),
                    (48, 92, 9, 74),
                    (-24, 87, -64, 90),
                )
                self.path("df9464", (-95, 33), (-68, 44, -42, 35), w=2)
                self.path("793732", (-62, -82), (1, -94, 69, -78), w=2)
            self.path(
                ink,
                (-126, 22),
                (-150, -86, -116, -215, -3, -202),
                (99, -211, 166, -152, 122, -11),
                (101, -55, 80, -109, 47, -126),
                (-1, -63, -96, -99, -126, 22),
            )
            self.path(
                "39283f", (-128, -61), (-68, -189, 52, -187, 105, -130), (36, -163, -40, -134, -128, -61)
            )
            for i in range(4):
                self.path(
                    "794355", (-140, -64 - 15 * i), (-97, -159 - 14 * i, -56, -180 - 8 * i, 29, -202), w=3
                )
            self.path(
                "ffb450", (-154, -38), (-152, -179, -65, -234, 33, -207), (-57, -212, -137, -158, -154, -38)
            )
            if older:
                self.path("919295", (-136, -4), (-107, -83, -67, -98), (-113, -68, -120, 17))
                self.path("77758a", (98, -97), (139, -83, 127, -4), (122, -45, 98, -97))
            else:
                self.path("231325", (54, -132), (101, -68, 88, -18, 114 + 10 * sin(t * 3), 34), w=4)
                self.path("231325", (-87, -99), (-109, -32, -100, 6, -145 + 12 * cos(t * 3), 78), w=3)

    def rope(self, x, y, length, t, w=15):
        def point(i):
            return (x + i, y + 9 * sin(i * 0.028 + 5 * t) + 4 * cos(i * 0.042 + 3 * t))

        pts = [point(i) for i in range(0, length, 6)]
        for hue, thick in (("35122b", w + 6), ("ad4824", w + 3), ("ffb549", w)):
            self.path(hue, *pts, w=thick)
        for i in range(int(17 * t) % 17, length - 14, 17):
            u, v = point(i)
            self.path("fff0a1", (u, v - w * 0.37), (u + 9, v - w * 0.12, u + 10, v + w * 0.36), w=w * 0.21)

    def bell(self, t):
        bronze = gradient(
            -155, 0, 158, 0, "742134", "f38827", "ffdc79", "fff2ad", "ef8a28", "862435", "30192c", "ed9843"
        )
        self.oval("070d20a0", 0, 301, 191, 62)
        self.oval(bronze, 0, 0, 38, 45, w=17)
        with self.at(0, -415, 1, 90):
            self.rope(0, 0, 431, t, 24)
        self.path(
            bronze,
            (-179, 270),
            (-105, 211, -172, 47, -14, 26),
            (165, 19, 90, 192, 179, 270),
            (145, 326, -145, 326, -179, 270),
        )
        for y, x in ((62, 80), (83, 99), (208, 143), (220, 146), (240, 155)):
            self.path("953529", (-x, y), (0, y - 28, x, y), w=10)
            self.path(bronze, (-x, y - 4), (0, y - 32, x, y - 4), w=7)
        for i in range(-3, 4):
            self.star(i * 34, 142 + 2 * i * i, 21, "bf5629")
            self.star(i * 34, 141 + 2 * i * i, 14, LIT)
        self.oval(bronze, 0, 272, 186, 44)
        self.oval("32102a", 0, 279, 171, 33)
        self.oval("83232b", 0, 272, 141, 19)
        x = 114 * sin(5 * t - 0.9)
        self.path("7f3923", (x * 0.47, 265), (x, 332), w=19)
        self.oval(gradient(x - 31, 0, x + 24, 0, LIT, "ff9226", "79222b"), x, 326, 32)
        self.star(-60, 65, 23 + 12 * cos(t * 9))
        self.glow(-61, 67, 102, "fffbaa", 0.54)
        for i in range(3):
            phase = (t * 1.55 + i / 3) % 1
            self.oval(
                GOLD, 0, 288, 182 + phase * 290, 44 + phase * 130, w=5 * (1 - phase), alpha=(1 - phase) ** 2
            )

    def watch(self, t):
        steel = gradient(-164, -31, 164, 62, "243752", "83c8ce", "fff9cf", "47677e", "bed1c9")
        self.box(gradient(-187, 0, 220, 0, "ffd477", "bf5a3e", "642737"), -204, -660, 408, 1450, 90)
        for i in range(-6, 7):
            self.box(steel, -94, 61 * i, 188, 59, 12)
            self.box("152036", -65, 61 * i, 130, 58, 8)
            self.box("41747e", -52, 61 * i, 104, 53, 8)
        self.box(steel, 169, -19, 45, 40, 8)
        for r, hue in (
            (190, INK),
            (184, steel),
            (166, INK),
            (162, "e7bd79"),
            (157, gradient(0, -168, 0, 130, "316a76", "0f1f37", INK)),
        ):
            self.oval(hue, 0, 0, r)
        for i in range(60):
            with self.at(0, 0, 1, i * 6):
                self.path(
                    LIT if i % 5 == 0 else "76abad",
                    (0, -146),
                    (0, -122 if i % 5 == 0 else -137),
                    w=6 if i % 5 == 0 else 2,
                )
        for ang, length, width, hue in (
            (-58, 87, 14, LIT),
            (35, 114, 9, LIT),
            (110 + 6 * int(t) + 5 * ease(t % 1 * 8), 136, 4, "ff503f"),
        ):
            with self.at(0, 0, 1, ang):
                self.path(hue, (0, 26), (0, -length), w=width)
        self.oval("f14a32", 0, 0, 12)
        with self.at(0, 0, 1, -38):
            self.c.clipPath(sk.Path().addCircle(0, 0, 158), True)
            x = -250 + 530 * (t * 0.53 % 1)
            self.box("fffac535", x, -200, 52, 400)
            self.box("fffac573", x + 67, -200, 12, 400)

    def tea(self, t):
        self.box(gradient(0, -300, 0, 550, "102c40", "426575", "112439", "121326"), -670, -300, 1340, 1050)
        for i in range(-8, 9):
            self.path("101b35", (i * 51, -300), (i * 283, 711), w=4)
        for y in (-193, -91, 54, 282, 544):
            self.path("132442", (-700, y), (700, y), w=3)
        self.oval("1b1427", 4, 83, 323, 116)
        self.oval(gradient(-212, 0, 240, 0, "723239", "e27b23", "ad3d19", "47192a"), 4, 76, 321, 110)
        for i in range(4):
            u = (t * 0.86 + i * 0.25) % 1
            self.oval("ffde80", 60, 84, 224 * u + 2, 77 * u + 1, w=3, alpha=1 - u)
        with self.at(-93, -45, 0.84, -16):
            self.oval("f1c974", 100, 0, 61, 56, w=21)
            self.path(
                gradient(-124, 0, 114, 0, "a64435", "ff9552", "ffe3a2", "fa9b56", "af4a37"),
                (-120, -68),
                (-110, 100, -72, 117, 7, 119),
                (105, 115, 105, 89, 120, -68),
            )
            self.oval("ffdc8c", 0, -64, 120, 43)
            self.oval("4a1223", 0, -63, 109, 35)
            self.oval("ac3b1a", 0, -54, 100, 24)
            self.oval("ffbe4b", 30, -52, 45, 7)
            for i in range(3):
                x = i * 54 - 56
                f = 42 * sin(2.7 * t + i)
                self.path("ffe6af56", (x, -78), (x + f, -165, x - f, -204, x + f, -251), w=9)
        with self.at(6, 87 + 25 * sin(4 * t), 1, -9 + 4 * sin(t * 3)):
            self.rope(-590, 0, 1180, 5 * t, 12)

    def grille(self, t):
        self.box(gradient(0, 0, 0, 710, "100f28", "6b2835", "e57729", "311934"), -420, -240, 1490, 970)
        self.glow(329, 360, 309, "ffb731")
        for i in range(-6, 12):
            x = 100 * i
            self.box("381833", x, -130, 28, 810)
            self.box("ffaf48", x + 27, -100, 3, 750)
            for a in (-1, 1):
                self.path("111127", (x, 0), (x + 200 * a, 610), w=15)
                self.path("475371", (x + 5, 0), (x + 200 * a + 5, 610), w=3)
        self.box("122639", -400, 565, 1480, 57)
        self.box("32828d", -400, 565, 1480, 6)
        self.box("eb8f4b", -400, 617, 1480, 4)
        for x in range(-380, 1000, 47):
            self.oval("357986", x, 590, 6)
        self.box(gradient(0, 650, 0, 950, "7f3837", "211630", "090e1d"), -490, 660, 1560, 630)
        x = 255 + 22 * sin(6 * t)
        self.path("ffd365", (x, 632), (x + 12, 678, 71, 789, -261, 925), w=17)
        self.glow(x, 641, 60, "ffbe41")

    def hand(self, t):
        skin = gradient(-160, 0, 133, 0, "7d2532", "e27542", "ffb858")
        self.path(
            skin,
            (-239, 540),
            (-124, 203),
            (-134, 104, -115, 64),
            (-79, -23),
            (82, -30),
            (106, 108, 1, 216),
            (-45, 540),
        )
        self.path("922032", (-214, 371), (-146, 439, -51, 426), (-71, 712), (-340, 677))
        for i in range(4):
            self.path(
                GOLD if i % 2 else "fff1ad",
                (-163 - i * 5, 241 + 22 * i),
                (-94, 301 + 22 * i, -15 - i * 6, 282 + 22 * i),
                w=12,
            )
        for i in range(4):
            x = -92 + 49 * i
            h = 100 + 24 * sin(i) + 18 * sin(4 * t + i)
            self.box("642634", x - 24, -h, 53, h + 162, 25)
            self.box(skin, x - 21, -h, 48, h + 154, 23)
            self.box("fda478", x - 12, -h + 8, 30, 36, 15)
        self.rope(-560, 5, 1120, t, 24)
        with self.at(10 + 18 * sin(t * 4), 0, 1.12, 12 * sin(t * 4)):
            for a in (-41, 41):
                with self.at(0, 0, 1, a):
                    for col, w in (("5b1a28", 32), ("dc7429", 24), ("ffda78", 12)):
                        self.oval(col, 0, 0, 83, 35, w=w)
            for x in (-14, 6, 26):
                self.path("923527", (x + 15, -37), (x - 14, 39), w=24)
                self.path("ffb649", (x + 13, -37), (x - 16, 35), w=17)
            self.star(26, -40, 15 + 13 * sin(7 * t))
        self.path(
            skin,
            (-115, 188),
            (-190, 78, -193, 7, -128, -53),
            (-94, -84, -63, -32, -78, -8),
            (-123, 55, -8, 70, -48, 135),
        )
        self.oval("ffbe83", -105, -24, 22, 24)

    def atmosphere(self, t):
        for i in range(68):
            x = (i * 137.2 + 24 * sin(t + i)) % 575 - 16
            y = (i * 83.4 - t * (12 + 6 * (i % 5))) % 1000 - 18
            r = 1 + (i % 4) * 0.45
            if i % 7 == 0:
                self.glow(x, y, r * 11, "ff994d", 0.35)
            self.oval("ffda89", x, y, r, alpha=0.36 + 0.33 * sin(i * 7 + t * 3))
        self.box(gradient(0, 644, 0, 956, "100b2400", "08071aa1", "070817"), 0, 644, 540, 316)


SHOTS = (
    ("ring", "blackout", "echo"),
    ("ravi", "balcony", "memory"),
    ("question", "silence", "answer", "watch"),
    ("third", "down", "spill", "cord"),
    ("realize", "who", "grille"),
    ("tug", "resist", "knot", "eyes", "warning"),
)


def compose(a, shot, t, u, clock, speaking=1):
    """Blocking and camera moves, keyed to the duration of each spoken line."""
    p = ease(u)
    pan = 2 * p - 1
    sway = 5 * sin(clock * 2)
    light = 1
    if shot == "blackout":
        light = 1 - 0.92 * ease((u - 0.43) * 13)
    with a.at(270 + pan * 25, 427 + sway, 1.15 + 0.09 * p, pan * 1.6), a.at(-270, -427):
        a.theatre(clock, light)
    if shot in ("ring", "echo", "third"):
        pulse = exp(-4 * t)
        with a.at(
            270 + 14 * sin(49 * t) * pulse,
            238 - 48 * pan,
            1.08 + 0.35 * p + (0.38 if shot == "third" else 0),
            (17 + 10 * pulse) * sin(t * 5),
        ):
            a.bell(t)
        a.glow(79, 226, 196, "ffbf39", 0.4 + 0.26 * cos(5 * t))
    elif shot == "blackout":
        with a.at(246 + 45 * p, 404 + sway, 1.24 + 0.19 * p, 4):
            a.person(clock, look=10 - 19 * ease((u - 0.5) * 7), down=-6 * p, shock=p, tilt=-12 * p)
        a.box("070d29", 388, 594 - 70 * p, 235, 508, 32)
        a.box("436577", 402, 611 - 70 * p, 136, 172, 9)
        y = 627 - 70 * p + 103 * ease((u - 0.26) * 6)
        a.path("293048", (465, 693 - 70 * p), (367, y), w=32)
        a.box("ff5229", 321, y - 29, 113, 58, 26)
        a.path("e68149", (175, 900), (252, 672, 345, y + 21), w=69)
        for i in range(3):
            a.box("ffac6b", 333 + i * 25, y - 36, 23, 72, 11)
        a.path(
            gradient(0, 124, 489, 830, "06214b88", "03041ade"),
            (0, 0),
            (540, 0),
            (540, 960),
            (0, 960),
            alpha=1 - light,
        )
        a.glow(91, 277, 330, "41d7ec", 0.34 * (1 - light))
    elif shot in ("balcony", "memory"):
        with a.at(
            270 + pan * 76, 454, 1.3 + 0.48 * p if shot == "balcony" else 2.04 + 0.38 * p, -5 + pan * 3
        ):
            for row in (-1, 0, 1):
                for i in range(-3, 4):
                    with a.at(i * 151 + row * 22, row * 155):
                        a.seat(row == 0 and i == 0)
            a.path(
                gradient(0, -280, 0, 139, "fff1a790", "ffc25900"),
                (32, -389),
                (144, -389),
                (96, 117),
                (-137, 129),
            )
            a.glow(0, -45, 141, "ffa62d", 0.35 + 0.2 * sin(3 * t))
            if shot == "memory":
                for i in range(13):
                    with a.at(50 * cos(i * 2.41 + t), -20 - ((t * 39 + 13 * i) % 148), 1, 60 * t + i * 30):
                        a.oval("ffedb9", 0, 0, 3, 7)
        if shot == "balcony":
            with a.at(76 - pan * 86, 694, 1.07, 10):
                a.person(clock, look=8, down=-7, shock=0.9)
    elif shot in ("ravi", "silence", "answer", "warning"):
        close = shot == "warning"
        with a.at(287 - 53 * pan, 409 + sway, 1.36 + 0.25 * p + (0.29 if close else 0), -4, True):
            a.person(
                clock,
                True,
                look=-7 + 16 * ease((u - 0.32) * 6),
                down=6 - 9 * p,
                talk=speaking if (shot == "answer" and u > 0.36 or close) else 0,
                shock=0.74 if close else 0.17,
                tilt=8 - 14 * p,
            )
        if close:
            a.glow(471, 644, 264, "fe4322", 0.35)
    elif shot in ("question", "down", "realize", "who", "resist"):
        lean = 1 if shot in ("down", "resist") else -1
        if shot == "question":
            with a.at(428 + 40 * p, 376, 0.78, 0, True):
                a.person(clock, True, look=-6, tilt=9)
        scale = {"question": 1.12, "down": 1.42, "realize": 1.28, "who": 1.82, "resist": 1.4}[shot]
        with a.at(
            (174 if shot == "question" else 267) + pan * 45, 396 + sway + lean * p * 47, scale + 0.21 * p, -3
        ):
            a.person(
                clock,
                look=10 - 18 * ease((u - 0.4) * 6),
                down=lean * 8 * ease(u * 3),
                talk=speaking if shot in ("question", "realize", "who") else 0,
                shock=0.45 + 0.4 * p,
                tilt=lean * (15 * p - 4),
            )
        if shot == "resist":
            with a.at(327, 680 + 34 * sin(t * 5), 0.86, -18):
                a.hand(t)
    elif shot == "eyes":
        with a.at(130 - 72 * pan, 412 + sway, 1.03 + 0.16 * p, 5):
            a.person(clock, look=11, shock=0.8, tilt=-8)
        with a.at(436 - 48 * pan, 347 + sway, 1.08 + 0.2 * p, -6, True):
            a.person(clock, True, look=-10 + 21 * ease((u - 0.31) * 5), down=7 - 9 * p, tilt=4 + 7 * p)
        with a.at(229 - pan * 100, 734, 0.84, -17):
            a.hand(t)
    elif shot == "watch":
        with a.at(266 + 51 * pan, 437, 1.02 + 0.43 * p, 33 - pan * 18):
            a.watch(t)
    elif shot in ("spill", "cord"):
        with a.at(
            282 - pan * 75, 481 - pan * 45, 1.25 + 0.29 * p + (0.56 if shot == "cord" else 0), -5 + pan * 6
        ):
            a.tea(t)
    else:
        with a.at(269 - pan * 75, 360 + sway, 1.07 + 0.27 * p, pan * 4), a.at(-270, -420):
            a.grille(t)
        if shot in ("tug", "knot"):
            with a.at(240 + 44 * sin(5 * t), 459 - 72 * ease(u * 3), 1.12 + p * 0.53, pan * 19 - 15):
                a.hand(t)
    a.atmosphere(clock)
    if shot in ("ring", "echo", "third", "tug"):
        a.path("ffcc7a", (0, 0), (540, 0), (540, 960), (0, 960), alpha=0.64 * exp(-9 * t))
