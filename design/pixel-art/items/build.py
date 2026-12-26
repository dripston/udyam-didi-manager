"""Udyam Didi item sprites (24x24) - drawn with pixel-art-studio.

Brief: 24x24 icons, light from top-left, one shared ink outline (#2B1D14) outside,
hue-shifted ramps per material, 4-7 colours per item + ink.
Run:  python build.py   -> out/<name>.png (1x) + preview.png
"""
import sys, os
SK = os.environ.get("PIXELSTUDIO", r"../../../.tools/pixel-art-studio/scripts")
sys.path.insert(0, SK)
from pixelstudio import Sprite, ramp

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)

INK = "#2B1D14"
GOLD = ramp("#F2B705", 5, hue_shift=18)      # coin, star, lid
RED = ramp("#C62828", 4, hue_shift=14)       # jar cloth, tin
PICK = ramp("#DA5A1B", 4, hue_shift=20)      # mango pickle
MITTI = ramp("#B5651D", 4, hue_shift=14)     # terracotta
BOX = ramp("#C9955C", 4, hue_shift=12)       # cardboard
PAP = ramp("#E8C98A", 4, hue_shift=10)       # papad
CREAM = "#FBF1DC"
FLAME = ["#C2410C", "#F28C1B", "#F7C531", "#FFF3B0"]
LEMON = ramp("#D4A514", 4, hue_shift=20)    # lemon pickle
GREEN = ramp("#3D6B35", 4, hue_shift=14)    # mehendi: lemon cloth, shield
NEEL = ramp("#2E4A8B", 4, hue_shift=14)     # Didi's voice: mic, speaker waves
STEEL = ramp("#8A93A8", 4, hue_shift=10)


def rows(s, spec, color, only=None):
    """spec: {y: [(x0,x1), ...]} filled spans."""
    for y, spans in spec.items():
        for x0, x1 in spans:
            s.rect(x0, y, x1, y, color, only=only)


def finish(s, name):
    s.save_png(os.path.join(OUT, f"{name}.png"))
    s.save_png(os.path.join(OUT, f"{name}@8x.png"), scale=8)
    return s


# ---------------------------------------------------------------- jar (achar)
def jar(PICK=PICK, RED=RED, name="jar"):
    s = Sprite(24, 24, palette=PICK + RED[:4] + ["#E9D9B0", "#FFF6E0", CREAM, INK])
    body = {9: [(7, 16)], 21: [(7, 16)]}
    for y in range(10, 21):
        body[y] = [(6, 17)]
    rows(s, body, PICK[0])                                   # darkest = silhouette
    rows(s, {y: [(6, 16)] for y in range(9, 21)}, PICK[1], only="opaque")   # shift to light
    rows(s, {y: [(7, 13)] for y in range(10, 17)}, PICK[2], only="opaque")
    for x, y in [(9, 18), (10, 18), (13, 19), (14, 19), (15, 11), (14, 11)]:
        s.px(x, y, PICK[3])                                  # mango pieces
    s.rect(7, 9, 16, 10, "#E9D9B0", only="opaque")         # glass headspace above the pickle
    s.rect(7, 9, 9, 9, "#FFF6E0")
    s.rect(9, 14, 14, 18, CREAM)                             # label
    s.rect(10, 16, 13, 16, RED[1])
    s.rect(7, 11, 7, 18, "#FFF6E0")                          # glass highlight
    s.px(8, 10, "#FFF6E0")
    s.rect(8, 7, 15, 8, "#E9D9B0")                           # neck
    s.rect(8, 7, 9, 7, "#FFF6E0")
    rows(s, {3: [(7, 16)], 4: [(6, 17)], 5: [(6, 17)]}, RED[1])   # cloth lid
    s.rect(7, 3, 10, 3, RED[2]); s.rect(6, 4, 7, 4, RED[2])
    s.rect(15, 4, 17, 5, RED[0])
    s.rect(6, 6, 17, 6, INK)                                 # string
    s.rect(6, 7, 17, 7, RED[1])                              # cloth below string
    for x in (7, 10, 13, 16):
        s.px(x, 7, RED[0])
    s.outline(INK, where="outside")
    return finish(s, name)


# ---------------------------------------------------------------- coin (sikka)
RUPEE = ["#####", "....#", "#####", "...#.", "###..", ".##..", "..##.", "...##"]

def coin():
    s = Sprite(24, 24, palette=GOLD + [INK])
    s.circle(11, 12, 8, GOLD[0], fill=True)
    s.circle(10, 11, 8, GOLD[2], fill=True, only="opaque")
    s.circle(9, 10, 5, GOLD[3], fill=True, only="opaque")
    s.circle(11, 12, 6, GOLD[1])                             # raised rim
    for j, r in enumerate(RUPEE):
        for i, ch in enumerate(r):
            if ch == "#":
                s.px(9 + i, 8 + j, GOLD[1])
    s.px(6, 7, GOLD[4]); s.px(7, 6, GOLD[4]); s.px(6, 8, GOLD[4])   # shine
    s.outline(INK, where="outside")
    return finish(s, "coin")


# ---------------------------------------------------------------- diya
def diya():
    s = Sprite(24, 24, palette=MITTI + FLAME + [GOLD[2], "#4A2C17", INK])
    bowl = {11: [(20, 21)], 12: [(3, 21)], 13: [(3, 20)], 14: [(4, 19)],
            15: [(5, 18)], 16: [(6, 17)], 17: [(8, 15)], 18: [(9, 14)]}
    rows(s, bowl, MITTI[0])
    rows(s, {12: [(3, 20)], 13: [(3, 19)], 14: [(4, 17)], 15: [(5, 15)], 16: [(6, 12)], 17: [(8, 10)]}, MITTI[1], only="opaque")
    s.rect(3, 12, 20, 12, MITTI[2])                          # lit rim
    s.rect(6, 12, 17, 12, "#4A2C17")                         # oil seen over the rim
    s.rect(4, 13, 7, 13, MITTI[3])
    for x in (7, 10, 13, 16):
        s.px(x, 14, GOLD[2])                                 # painted dots
    s.px(20, 10, INK)                                        # wick
    s.outline(INK, where="outside")
    fl = {2: [(20, 20)], 3: [(20, 20)], 4: [(19, 21)], 5: [(19, 21)],
          6: [(18, 22)], 7: [(18, 22)], 8: [(18, 22)], 9: [(19, 21)]}
    rows(s, fl, FLAME[0])
    rows(s, {3: [(20, 20)], 4: [(20, 20)], 5: [(20, 20)], 6: [(19, 21)], 7: [(19, 21)], 8: [(19, 21)], 9: [(20, 20)]}, FLAME[1])
    rows(s, {6: [(20, 20)], 7: [(20, 20)], 8: [(19, 21)]}, FLAME[2])
    s.px(20, 8, FLAME[3])
    s.px(20, 10, INK)
    return finish(s, "diya")


# ---------------------------------------------------------------- gullak
def gullak():
    s = Sprite(24, 24, palette=MITTI + GOLD[1:4] + [CREAM, INK])
    s.circle(11, 14, 7, MITTI[0], fill=True)
    s.rect(8, 21, 14, 21, MITTI[0])                          # foot
    s.circle(10, 13, 7, MITTI[1], fill=True, only="opaque")
    s.circle(8, 11, 3, MITTI[2], fill=True, only="opaque")
    s.px(7, 10, MITTI[3]); s.px(8, 9, MITTI[3])
    s.rect(4, 15, 18, 15, MITTI[0], only="opaque")           # painted band
    for x in (6, 9, 12, 15):
        s.px(x, 14, CREAM)
    # coin half inside the slot
    s.circle(11, 4, 3, GOLD[1], fill=True)                   # coin dropping in
    s.circle(10, 3, 2, GOLD[2], fill=True, only=GOLD[1])
    s.px(9, 2, GOLD[3]); s.px(10, 2, GOLD[3])
    s.rect(11, 3, 11, 5, GOLD[1])                            # coin edge mark
    s.rect(7, 7, 15, 7, INK)                                 # slot
    s.outline(INK, where="outside")
    return finish(s, "gullak")


# ---------------------------------------------------------------- parcel
def parcel():
    s = Sprite(24, 24, palette=BOX + ["#E6C089", "#FFFFFF", "#9C8A78", INK])
    s.rect(4, 9, 19, 20, BOX[1])                             # front
    s.rect(18, 9, 19, 20, BOX[0])                            # shade side
    s.rect(4, 20, 19, 20, BOX[0])
    s.rect(3, 5, 20, 8, BOX[2])                              # lid
    s.rect(3, 5, 9, 5, BOX[3])
    s.rect(19, 5, 20, 8, BOX[1])
    s.rect(4, 9, 17, 9, BOX[0])                              # lid shadow
    s.rect(11, 5, 12, 20, "#E6C089")                         # tape
    s.rect(12, 9, 12, 20, BOX[2])
    s.rect(14, 13, 17, 16, "#FFFFFF")                        # label
    s.rect(15, 14, 16, 14, "#9C8A78"); s.rect(15, 15, 16, 15, "#9C8A78")
    s.outline(INK, where="outside")
    return finish(s, "parcel")


# ---------------------------------------------------------------- star (XP)
STAR = {2: [(11, 11)], 3: [(11, 11)], 4: [(10, 12)], 5: [(10, 12)], 6: [(9, 13)], 7: [(9, 13)],
        8: [(2, 20)], 9: [(3, 19)], 10: [(5, 17)], 11: [(6, 16)], 12: [(7, 15)], 13: [(7, 15)],
        14: [(6, 16)], 15: [(6, 10), (12, 16)], 16: [(5, 9), (13, 17)], 17: [(5, 8), (14, 17)],
        18: [(4, 6), (16, 18)]}

def star():
    s = Sprite(24, 24, palette=GOLD + [INK])
    rows(s, STAR, GOLD[1])
    for y, spans in STAR.items():                            # left/top facets lit
        for x0, x1 in spans:
            for x in range(x0, x1 + 1):
                if x <= 11 and y <= 13:
                    s.px(x, y, GOLD[3])
                elif x <= 11 or y <= 9:
                    s.px(x, y, GOLD[2])
    s.px(10, 5, GOLD[4]); s.px(10, 6, GOLD[4]); s.px(9, 7, GOLD[4])
    s.outline(INK, where="outside")
    return finish(s, "star")


# ---------------------------------------------------------------- masala tin
def tin():
    s = Sprite(24, 24, palette=RED + GOLD[0:4] + [CREAM, PICK[1], INK])
    s.rect(5, 8, 18, 20, RED[1])                             # body
    s.rect(6, 8, 8, 20, RED[2]); s.rect(7, 8, 7, 20, RED[3]) # cylinder light
    s.rect(16, 8, 18, 20, RED[0])
    rows(s, {4: [(7, 16)], 5: [(5, 18)], 6: [(5, 18)]}, GOLD[2])   # lid top
    s.rect(7, 4, 10, 4, GOLD[3])
    s.rect(4, 7, 19, 7, GOLD[1])                             # lid rim
    s.rect(17, 5, 18, 7, GOLD[0])
    s.rect(9, 11, 15, 16, CREAM)                             # label
    rows(s, {13: [(11, 13)], 14: [(10, 14)], 15: [(10, 14)]}, PICK[1])   # masala mound
    s.rect(5, 20, 18, 20, RED[0])
    s.outline(INK, where="outside")
    return finish(s, "tin")


# ---------------------------------------------------------------- papad
TOP = {5: [(7, 16)], 6: [(4, 19)], 7: [(3, 20)], 8: [(2, 21)], 9: [(3, 20)], 10: [(4, 19)], 11: [(7, 16)]}

def papad():
    s = Sprite(24, 24, palette=PAP + ["#A9743B", "#5A3A22", INK])
    sides = {y: [(2, 21)] for y in range(8, 15)}
    sides.update({15: [(3, 20)], 16: [(4, 19)], 17: [(7, 16)]})
    rows(s, sides, PAP[1])
    for y in (12, 14, 16):                                   # layer edges
        s.rect(2, y, 21, y, PAP[0], only="opaque")
    s.rect(19, 9, 21, 15, PAP[0], only="opaque")
    rows(s, TOP, PAP[2])
    rows(s, {6: [(5, 10)], 7: [(4, 8)], 8: [(3, 5)]}, PAP[3])    # lit arc
    for x, y in [(9, 7), (10, 7), (10, 8), (15, 8), (16, 8), (12, 10), (13, 10), (17, 6), (6, 9), (13, 6), (14, 6)]:
        s.px(x, y, "#A9743B")                                # roasted blisters (2-3 px clusters)
    for x, y in [(8, 9), (18, 8), (12, 7), (5, 8)]:
        s.px(x, y, "#5A3A22")                                # black pepper
    s.outline(INK, where="outside")
    return finish(s, "papad")


# ---------------------------------------------------------------- mic (talk to Didi)
def mic():
    s = Sprite(24, 24, palette=NEEL + STEEL + [INK])
    rows(s, {2: [(9, 14)], 3: [(8, 15)]}, NEEL[1])
    for y in range(4, 13):
        s.rect(8, y, 15, y, NEEL[1])
    rows(s, {13: [(9, 14)]}, NEEL[1])
    s.rect(9, 3, 10, 11, NEEL[2]); s.rect(9, 3, 9, 6, NEEL[3])     # lit left
    s.rect(14, 4, 15, 12, NEEL[0])
    for y in (5, 7, 9, 11):                                        # grille slots
        s.rect(11, y, 13, y, NEEL[0])
    for (x, y) in [(5, 9), (5, 10), (5, 11), (6, 12), (6, 13), (7, 14), (8, 15), (9, 16),
                   (10, 16), (11, 16), (12, 16), (13, 16), (14, 16), (15, 15), (16, 14), (17, 13),
                   (17, 12), (18, 11), (18, 10), (18, 9)]:
        s.px(x, y, STEEL[1])                                       # holder arc
    s.rect(11, 17, 12, 19, STEEL[1]); s.px(11, 17, STEEL[3])        # stem
    s.rect(7, 20, 16, 21, STEEL[2]); s.rect(7, 21, 16, 21, STEEL[0])  # base
    s.outline(INK, where="outside")
    return finish(s, "mic")


# ---------------------------------------------------------------- speaker (Suno)
def speaker():
    s = Sprite(24, 24, palette=STEEL + NEEL + [INK])
    s.rect(2, 9, 6, 15, STEEL[1]); s.rect(2, 9, 6, 9, STEEL[3])    # box
    for i, (y0, y1) in enumerate([(8, 16), (7, 17), (6, 18), (5, 19), (4, 20)]):
        s.rect(7 + i, y0, 7 + i, y1, STEEL[2] if i < 2 else STEEL[1])   # cone
    s.rect(7, 8, 9, 9, STEEL[3])
    s.rect(11, 4, 11, 20, STEEL[0])
    for (x, y0, y1) in [(14, 10, 14), (17, 7, 17), (20, 4, 20)]:   # waves
        s.rect(x, y0 + 1, x, y1 - 1, NEEL[2])
        s.px(x - 1, y0, NEEL[2]); s.px(x - 1, y1, NEEL[2])
    s.outline(INK, where="outside")
    return finish(s, "speaker")


# ---------------------------------------------------------------- warn (shikayat)
def warn():
    s = Sprite(24, 24, palette=GOLD + [INK])
    for y in range(3, 21):
        half = (y - 3) * 0.62
        s.rect(round(11.5 - half - 0.5), y, round(11.5 + half), y, GOLD[2])
    for y in range(3, 21):                                         # lit left face, shaded right
        half = (y - 3) * 0.62
        s.rect(round(11.5 - half - 0.5), y, round(11.5 - half - 0.5) + 1, y, GOLD[3])
        s.rect(round(11.5 + half) - 1, y, round(11.5 + half), y, GOLD[1])
    s.rect(1, 20, 22, 20, GOLD[1])
    s.rect(11, 8, 12, 15, INK); s.rect(11, 17, 12, 18, INK)        # "!"
    s.outline(INK, where="outside")
    return finish(s, "warn")


# ---------------------------------------------------------------- sun (Aaj)
def sun():
    s = Sprite(24, 24, palette=GOLD + FLAME[:2] + [INK])
    for (x0, y0, x1, y1) in [(11, 1, 12, 3), (11, 20, 12, 22), (1, 11, 3, 12), (20, 11, 22, 12)]:
        s.rect(x0, y0, x1, y1, FLAME[1])                           # straight rays
    for (x, y) in [(4, 4), (5, 5), (19, 4), (18, 5), (4, 19), (5, 18), (19, 19), (18, 18)]:
        s.px(x, y, FLAME[1])                                       # diagonal rays
    s.circle(11, 11, 6, GOLD[1], fill=True)
    s.circle(10, 10, 5, GOLD[2], fill=True, only="opaque")
    s.circle(9, 9, 3, GOLD[3], fill=True, only="opaque")
    s.px(8, 7, GOLD[4]); s.px(7, 8, GOLD[4])
    s.outline(INK, where="outside")
    return finish(s, "sun")


# ---------------------------------------------------------------- shield (Safety First)
def shield():
    s = Sprite(24, 24, palette=GREEN + [CREAM, INK])
    for y in range(3, 22):
        if y <= 12:
            x0, x1 = 4, 19
        else:
            k = (y - 12) * 0.85
            x0, x1 = round(4 + k), round(19 - k)
        s.rect(x0, y, x1, y, GREEN[1])
        s.rect(x0, y, x0 + 1, y, GREEN[2])
        s.rect(x1 - 1, y, x1, y, GREEN[0])
    s.rect(4, 3, 19, 3, GREEN[3]); s.rect(4, 3, 5, 8, GREEN[3])
    for (x, y) in [(7, 11), (8, 12), (9, 13), (10, 14), (11, 13), (12, 12), (13, 11), (14, 10), (15, 9), (16, 8)]:
        s.rect(x, y, x, y + 1, CREAM)                              # tick
    s.outline(INK, where="outside")
    return finish(s, "shield")


if __name__ == "__main__":
    names = ["jar", "jar_lemon", "coin", "diya", "gullak", "parcel", "star", "tin", "papad",
             "mic", "speaker", "warn", "sun", "shield"]
    made = [jar(), jar(LEMON, GREEN, "jar_lemon"), coin(), diya(), gullak(), parcel(), star(), tin(), papad(),
            mic(), speaker(), warn(), sun(), shield()]
    for n, sp in zip(names, made):
        st = sp.stats(print_=False)
        print(n, {k: st[k] for k in ("colors_used", "isolated_px", "semi_alpha_px") if k in st})
