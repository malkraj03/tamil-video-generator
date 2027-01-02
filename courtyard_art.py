"""Shared offline vector artwork for the illustrated Tamil courtyard."""
from math import pi, sin

from film_art import Art, ease, gradient

PROPS = ("clay_pot", "cut_pot", "tomato", "paddy", "oil_lamp")


class CourtyardArt(Art):
    def prop(self, name, clock):
        if name == "tomato":
            self.tomato(0, 0, 1)
        elif name in ("clay_pot", "cut_pot"):
            with self.at(0, -126):
                self.vessel(section=name == "cut_pot")
        elif name == "paddy":
            for stem in range(-2, 3):
                with self.at(0, 64, 1, stem*9):
                    self.path("747339", (0, 0), (-12, -120, 22, -144), w=3)
                    for j in range(11):
                        with self.at(20-27*j/10, -143+j*6, 1, 28 if j%2 else -32):
                            self.oval("b57926", 0, 0, 5, 11)
                            self.oval("ffdc75", -1, -2, 3, 8)
            self.box("a75728", -13, 39, 26, 9, 4)
        elif name == "oil_lamp":
            self.glow(31, -28, 95, "ffac39", .64)
            self.path("ff9c21", (32, -6), (4, -16, 37, -43, 34+6*sin(clock*7), -60),
                      (45, -33, 56, -18, 32, -6))
            self.oval("fff8a4", 32, -20, 7, 12)
            self.path("813922", (-49, 0), (-35, 43, 29, 41, 49, -5))
            self.oval("e08a4a", 0, -2, 49, 9)
            self.oval("6d3426", 0, -3, 41, 5)
            self.path("ffcf7d", (15, -3), (32, -11), w=5)
        else:
            raise ValueError("Unknown courtyard prop")

    def tomato(self,x,y,s,angle=0):
        with self.at(x,y,s,angle):
            self.oval("992a1b",0,4,32,27)
            self.oval(gradient(-15,-24,14,22,"ff9762","ef4826","c12716"),0,0,32,27)
            self.oval("ffd2a594",-17,-9,7,4)
            for j in range(5):
                with self.at(0,-21,1,72*j):
                    self.path("365c28",(0,4),(-5,0,-2,-6,0,-13),(4,-5,6,0,0,4))

    def jug(self,x,y,turn,flow,t):
        with self.at(x,y,1,turn):
            self.oval("925225",65,109,59,18)
            self.box(gradient(8,0,120,0,"9e481c","ffd379","c67527","854326"),8,0,114,110,19)
            self.oval("ffda8a",65,3,65,14)
            self.oval("754123",65,3,57,10)
            self.oval("79c6c4",64,5,51,7)
            self.box("f2b55d",6,80,117,7,3)
            self.path("8b4228",(250,-27),(132,54),w=39)
            self.oval("a65432",117,57,29,24)
            for j in range(3):
                self.path("ffd367",(134+7*j,19-4*j),(156+7*j,57-4*j),w=6)
            for j in range(3):
                self.path("bd6a42",(123,43+12*j),(99,52+11*j),w=11)
        if flow>0:
            for j in range(4):
                self.path("48aeca" if j!=2 else "c1fff4",(x+j*3,y+4),
                          (x-17,y+28,x-18+j*3+2*sin(14*t+j),y+flow),w=4)

    def vessel(self,section=False):
        clay=gradient(-150,0,153,0,"883a25","d87642","e29259","af4b2c","71301e")
        self.path(clay,(-127,0),(-174,76,-143,205,-72,252),(72,252),
                  (143,205,174,76,127,0))
        for j in range(4):
            self.path("692c214d",(-142,59+j*7),(0,78+j*7,142,59+j*7),w=3)
        for j in range(15):
            x=j*18-126
            self.path("ffd891bd",(x-9,119),(x,105),(x+9,119),w=3)
        self.oval("6c2d20",0,0,144,24)
        self.oval("efaa72",0,-4,144,24,w=9)
        if section:
            self.path("612a20",(-120,-5),(-158,70,-129,196,-63,236),(63,236),
                      (129,196,158,70,120,-5))

    def cross(self,t,insert,fill,wet,food,cloth,cool=0):
        self.vessel(True)
        with self.at(0,0):
            shape=self.path("5f3025",(-119,0),(-158,70,-129,196,-63,236),(63,236),
                            (129,196,158,70,119,0))
            self.c.clipPath(shape)
            self.box("eab761",-140,212-fill*208,280,245)
            self.box("825032",-140,4,280,233*wet)
            for j in range(320):
                x=(j*113)%276-138
                y=(j*53)%236
                if y>212-fill*208:
                    self.oval("fff3b288" if j%2 else "5c321f99",x,y,1+j%3)
        with self.at(0,-272*(1-insert)):
            self.path("dc7642",(-90,-6),(-115,83,-95,165,-47,211),(47,211),(95,165,115,83,90,-6))
            self.path("f8c793",(-78,-5),(-98,80,-84,156,-40,196),(40,196),(84,156,98,80,78,-5))
            if cool:
                self.path("57bdbb",(-78,-5),(-98,80,-84,156,-40,196),(40,196),(84,156,98,80,78,-5),alpha=.65*cool)
            self.box("ed8b54",-103,-15,206,17,8)
            for j,(x,y) in enumerate([(-32,161),(30,162),(0,118),(-53,102),(53,101),(-29,63),(28,61)]):
                r=ease((food-j*.065)/.5)
                if r:
                    self.tomato(x,y-(1-r)*332,.95,10*sin(t+j)*(1-r)+j*14)
        if 0<fill<1:
            for j in range(90):
                self.oval("eabb70",(-1)**j*(114+6*sin(j)),(j*37+t*340)%285-285,2+j%3)
        if cloth:
            with self.at(0,-140*(1-cloth)):
                self.path("257977",(-174,35),(-158,-16,-138,-30), (123,-30),(151,-27,173,36),
                          (62,8,-82,19,-174,35))
                for x in range(-128,145,32):
                    self.path("9fe1ce",(x,-29),(x*1.15,15),w=3)
                self.path("ffe299",(-164,13),(0,-5,166,13),w=5)

    def breeze(self,t,x,y):
        for j in range(4):
            u=(t*.56+j*.26)%1
            dx=x+u*530-265
            dy=y+j*27+8*sin(t*4+j)
            self.path("fffbe5",(dx-75,dy),(dx+58,dy+9,dx+77,dy-9,dx+50,dy-17),
                      (dx+32,dy-19,dx+27,dy-8,dx+39,dy-6),w=3,alpha=.8*sin(pi*u))

    def vapour(self,t,x,y,count):
        for j in range(count):
            u=(j*.439+t*.79)%1
            dx=x+16*sin(5*u+j)+j%5*13
            self.oval("dcfffd",dx,y-u*154,5-u*3,w=2,alpha=sin(pi*u))
            if j%3==0:
                self.star(dx+10,y-u*154,7*sin(pi*u),"fff0a4")
