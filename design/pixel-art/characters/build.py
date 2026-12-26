"""Character busts ("passport photos"): pixel-art-studio pass over codixel pixelations.

raw_bust40.png       <- step1_pixelate.js (codixel) from ref/bust_cartoon.png   (women)
raw_bust_oldman.png  <- step2_men.js     (codixel) from ref/bust_oldman.png    (men)
Here: lock to the kitchen palette, redraw faces, give every character their own
skin tone, hair, eyes, bindi / mustache, glasses, clothes.  Every bust is 40x52.
"""
import sys, os
SK = os.environ.get("PIXELSTUDIO", r"../../../.tools/pixel-art-studio/scripts")
sys.path.insert(0, SK)
from pixelstudio import Sprite, ramp
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out"); os.makedirs(OUT, exist_ok=True)
W, H = 40, 52

INK = "#2B1D14"
WHITE = "#FFF8EE"
RED, RED_D = "#C62828", "#8E1B1B"
GOLD = ["#C48F00", "#F2B705", "#FFD966"]
FRAME = "#3B2A20"
SKIN = {  # shade, base, light, blush
    "light":  ["#B07A55", "#D9A27A", "#EBC09A", "#E8987F"],
    "medium": ["#9C6644", "#C68B63", "#DDA67E", "#DE8E72"],
    "deep":   ["#6E4129", "#8F5A3A", "#A9714D", "#B4614A"],
}
HAIR = {
    "black": ["#1E1715", "#3A2C27"],
    "grey":  ["#7D7A76", "#B3AFA9"],
    "white": ["#B9B4AC", "#ECE8E1"],
}


def tone(c):
    return SKIN[c["skin"]]


def save(s, name):
    s.save_png(os.path.join(OUT, f"{name}.png"))
    s.save_png(os.path.join(OUT, f"{name}@6x.png"), scale=6)
    return s


def load_grid(path, table, default):
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    g = [[None] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            p = im.getpixel((x, y))
            if p[3]:
                g[y][x] = table.get(p[:3], default)
    return g, w, h


def frame_ring(s, x0, y0, x1, y1):
    """round-cornered glasses frame, outline only, with a lens glint"""
    s.line(x0 + 1, y0, x1 - 1, y0, FRAME); s.line(x0 + 1, y1, x1 - 1, y1, FRAME)
    s.line(x0, y0 + 1, x0, y1 - 1, FRAME); s.line(x1, y0 + 1, x1, y1 - 1, FRAME)


# =========================================================== women
RAW_W = {
    (0x4f, 0xb7, 0x9d): "saree", (0xcb, 0x9a, 0x78): "skin", (0x56, 0x3e, 0x26): "ink",
    (0x59, 0x5b, 0x58): "hair", (0x3e, 0x79, 0xab): "blouse", (0xe4, 0x7c, 0x9d): "border",
    (0xcf, 0xb9, 0x6c): "neck", (0xe7, 0xd1, 0x4a): "gold", (0xa2, 0x6d, 0x53): "bindi",
}
L_EYE = [(x, y) for x in range(6, 9) for y in range(18, 22)] + [(6, 15), (6, 16), (6, 17), (7, 17)]
R_EYE = [(x, y) for x in range(22, 25) for y in range(18, 24)] + [(21, 16), (23, 16), (22, 17), (24, 17)]


def woman(name, c):
    g, w, h = load_grid(os.path.join(HERE, "raw_bust40.png"), RAW_W, "ink")
    t, hair, sar = tone(c), HAIR[c.get("hair", "black")], c["saree"]
    s = Sprite(w, h)
    for y in range(h):
        for x in range(w):
            r = g[y][x]
            if r is None:
                continue
            col = {"ink": INK, "skin": t[1], "hair": hair[0], "blouse": c["blouse"],
                   "border": c["border"], "neck": GOLD[1], "gold": GOLD[1], "bindi": t[1],
                   "saree": sar[1]}[r]
            if r == "saree" and (x - 0.35 * y > 24 or x + 0.6 * y > 58):
                col = sar[0]
            if r == "saree" and x + y < 16:
                col = sar[2]
            if r == "skin" and x >= 28:
                col = t[0]
            s.px(x, y, col)
    for x in range(10, 20):
        if g[6][x] == "hair": s.px(x, 6, hair[1])
    for x in range(8, 13):
        if g[7][x] == "hair": s.px(x, 7, hair[1])
    for (x, y) in [(13, 11), (12, 12), (12, 13), (11, 13), (10, 14), (9, 14), (8, 15)]:
        if g[y][x] == "skin": s.px(x, y, t[2])
    s.rect(14, 11, 16, 14, t[1])                                  # clear the reference bindi

    eyes = c.get("eyes", "open")
    if eyes == "happy":                                           # closed smiling eyes
        for (x, y) in L_EYE + R_EYE:
            if g[y][x] == "ink": s.px(x, y, t[1])
        for (x, y) in [(5, 20), (6, 19), (7, 19), (8, 19), (9, 20), (21, 21), (22, 20), (23, 20), (24, 20), (25, 21)]:
            s.px(x, y, INK)
    else:
        s.px(7, 18, WHITE); s.px(23, 19, WHITE)
        if eyes == "lashes":
            s.px(5, 18, INK); s.px(5, 17, INK); s.px(25, 19, INK); s.px(26, 18, INK)

    b = c.get("bindi", "big")
    if b == "big":
        for (x, y) in [(14, 12), (16, 12), (14, 13), (16, 13)]: s.px(x, y, RED_D)
        s.px(15, 12, RED); s.px(15, 13, RED); s.px(15, 11, RED_D); s.px(15, 14, RED_D)
    elif b == "dot":
        s.px(15, 12, c.get("bindi_col", RED)); s.px(15, 13, c.get("bindi_col", RED))
    elif b == "tear":
        s.px(15, 11, RED_D); s.px(15, 12, RED_D); s.px(15, 13, RED); s.px(14, 13, RED_D); s.px(16, 13, RED_D)

    if c.get("sindoor"):
        for y in (5, 6, 7): s.px(16, y, RED)
    if c.get("nath"):                                             # nose ring
        for (x, y) in [(12, 21), (11, 22), (11, 23), (12, 24)]: s.px(x, y, GOLD[1])
        s.px(11, 22, GOLD[2])
    if c.get("stud"):
        s.px(16, 22, GOLD[2])
    if c.get("blush", True) and eyes != "happy":
        for (x, y) in [(9, 23), (10, 23), (25, 24), (26, 24)]: s.px(x, y, t[3])
    if c.get("lines"):                                            # smile lines + under-eye
        for (x, y) in [(11, 24), (11, 25), (20, 25), (20, 26), (6, 22), (7, 22), (23, 23), (24, 23)]:
            s.px(x, y, t[0])
    if c.get("glasses"):
        frame_ring(s, 4, 16, 10, 23); frame_ring(s, 20, 16, 26, 24)
        s.line(11, 18, 19, 18, FRAME)
    if c.get("headset"):
        # band hidden under the pallu; only the ear cup and mic arm show
        HS_D, HS, HS_L = "#2F3240", "#5B6378", "#9AA3B5"
        s.rect(1, 14, 4, 21, HS_D)                                # ear cup: dark rim
        s.rect(2, 15, 3, 20, HS); s.px(2, 15, HS_L); s.px(2, 16, HS_L); s.px(2, 17, HS_L)
        for (x, y) in [(1, 14), (4, 14), (1, 21), (4, 21)]: s.px(x, y, INK)   # rounded corners
        s.px(0, 15, INK); s.px(0, 16, INK); s.px(0, 17, INK); s.px(0, 18, INK); s.px(0, 19, INK)
        s.px(9, 23, t[1]); s.px(10, 23, t[1])                     # no blush under the mic
        arm = [(4, 22), (5, 22), (6, 23), (7, 23), (7, 24)]       # 2px-thick boom, lit on top
        for (x, y) in arm:
            s.px(x, y, HS_L); s.px(x, y + 1, HS)
        s.rect(8, 24, 10, 26, HS_D)                               # mic capsule
        s.px(8, 24, HS); s.px(10, 26, INK)
    return save(s, name)


# =========================================================== men
RAW_M = {(0xfe, 0xf2, 0xdf): "skin", (0x6e, 0x41, 0x00): "ink", (0xd0, 0xcf, 0x00): "body",
         (0xf4, 0xcf, 0xae): "skin", (0xfe, 0xfe, 0xfe): "tuft", (0xc1, 0xbe, 0xba): "tuft_d"}
OX, OY = 1, 2                                                     # raw -> canvas offset


def man(name, c):
    g, w, h = load_grid(os.path.join(HERE, "raw_bust_oldman.png"), RAW_M, "ink")
    t, hair = tone(c), HAIR[c.get("hair", "black")]
    s = Sprite(W, H)
    P = lambda x, y, col: s.px(x + OX, y + OY, col)

    # ---- body first (shoulders sit behind the chin)
    body = ramp(c["kurta"], 3, hue_shift=10)
    s.polygon([(13, 40), (26, 40), (38, 47), (38, 51), (1, 51), (1, 47)], body[1])
    for y in range(40, 52):                                       # light from top-left
        for x in range(1, 39):
            if not s.get(x, y):
                continue
            if x > 27 + (y - 40) * 0.2:
                s.px(x, y, body[0])
            elif x < 9 and y < 47:
                s.px(x, y, body[2])
    for y in range(36, 41):
        for x in range(15, 25):
            s.px(x, y, t[0] if x > 21 else t[1])
    s.line(19, 41, 19, 48, INK)                                   # placket
    for y in (43, 46): s.px(20, y, c.get("button", GOLD[1]))
    s.line(14, 40, 18, 42, body[2]); s.line(25, 40, 21, 42, body[0])   # collar edges
    if c.get("gamcha"):                                           # checked cloth on the shoulder
        for y in range(40, 52):
            for x in range(1, 39):
                d = (x - 6) - (y - 40) * 0.9
                if -3 <= d <= 3 and s.get(x, y):
                    s.px(x, y, RED if (x // 2 + y // 2) % 2 else WHITE)

    # ---- head from the reference silhouette, old features wiped
    for y in range(min(h, 36)):
        for x in range(w):
            r = g[y][x]
            if r is None or r == "body":
                continue
            if r == "ink" and 6 <= x <= 31 and 2 <= y <= 32:
                r = "skin"                                        # old eyes / nose / mouth / wrinkles
            side = x <= 3 or x >= 34
            if c.get("hairstyle", "bald") != "bald" and side and y < 15:
                continue                                          # no tufts: just ears below
            if r in ("tuft", "tuft_d"):
                if c.get("hairstyle", "bald") != "bald":
                    col = t[0] if (x in (2, 35) and 17 <= y <= 21) else t[1]   # ear + inner shade
                else:
                    col = hair[1] if r == "tuft" else hair[0]
            elif r == "skin":
                col = t[0] if x >= 29 else t[1]
            else:
                col = INK
            P(x, y, col)
    for (x, y) in [(9, 6), (10, 5), (11, 5), (8, 7), (9, 7), (10, 8)]:
        P(x, y, t[2])                                             # forehead light

    hs = c.get("hairstyle", "bald")
    if hs in ("short", "side"):
        for y in range(0, 36):
            for x in range(w):
                r = g[y][x]
                if r is None or r == "body":
                    continue
                line = 9 + max(0.0, abs(x - 18.5) - 8) * 1.25
                is_edge = r == "ink" and not (6 <= x <= 31 and 2 <= y <= 32)
                if y < line and not is_edge and 4 <= x <= 33:
                    P(x, y, hair[0])
        for x in range(10, 17): P(x, 2, hair[1])
        for x in range(8, 13): P(x, 3, hair[1])
        if hs == "side":
            for (x, y) in [(13, 1), (13, 2), (14, 3), (14, 4)]: P(x, y, hair[1])   # side parting
    elif hs == "pagdi":
        TB = ["#9E3A12", "#E2702A", "#F6A04D"]
        for y in range(-2, 11):
            for x in range(1, 37):
                inside = 0 <= y < h and g[y][x] is not None and g[y][x] != "body"
                bulge = 3 <= x <= 34 and y >= -2 + abs(x - 18.5) * 0.18
                if inside or bulge:
                    k = ((x + 2 * y) // 4) % 3
                    col = (TB[2], TB[1], TB[0])[k]
                    if x >= 30: col = TB[0] if k else TB[1]
                    P(x, y, col)
        for x in range(4, 34): P(x, 11, TB[0])
        P(18, 1, GOLD[1]); P(19, 1, GOLD[2]); P(18, 2, GOLD[0]); P(19, 2, GOLD[1])  # brooch
        for x in range(0, W):                                     # ink cap on the turban top
            for y in range(0, 16):
                if s.get(x, y):
                    s.px(x, y, INK); break

    # ---- face
    for (x, y) in [(12, 12), (13, 11), (14, 11), (15, 12), (22, 12), (23, 11), (24, 11), (25, 12)]:
        P(x, y, hair[0] if hs != "bald" else HAIR["grey"][0])
    for ex in (13, 23):                                           # eyes 2x3 + glint
        for yy in range(14, 17):
            P(ex, yy, INK); P(ex + 1, yy, INK)
        P(ex, 14, WHITE)
    for (x, y) in [(17, 20), (18, 20), (19, 20), (17, 21), (17, 22), (18, 23), (19, 23)]:
        P(x, y, INK)                                              # "c" nose, same as the women
    for (x, y) in [(14, 27), (15, 28), (16, 29), (17, 29), (18, 29), (19, 29), (20, 29), (21, 28), (22, 27)]:
        P(x, y, INK)                                              # smile
    if c.get("blush"):
        for (x, y) in [(8, 22), (9, 22), (28, 22), (29, 22)]: P(x, y, t[3])
    if c.get("wrinkles"):
        for x in list(range(12, 17)) + list(range(19, 25)): P(x, 6, t[0])
        for x in range(14, 23): P(x, 8, t[0])
        for (x, y) in [(10, 22), (10, 23), (11, 24), (27, 22), (27, 23), (26, 24)]: P(x, y, t[0])

    if c.get("beard"):
        for y in range(24, 36):
            for x in range(w):
                r = g[y][x]
                if r in ("skin",) or (r == "ink" and 6 <= x <= 31 and y <= 32):
                    if x <= 10 or x >= 27 or y >= 31:
                        P(x, y, hair[0] if (x + y) % 3 else hair[1])
        for x in range(16, 22): P(x, 30, t[1])                    # lip under the smile

    m = c.get("mustache")
    mc = HAIR[c.get("mustache_col", c.get("hair", "black"))]
    if m == "thin":
        for x in range(15, 23): P(x, 25, mc[0])
    elif m in ("thick", "white"):
        a, b2 = (mc[0], mc[1]) if m == "thick" else (mc[1], mc[0])
        for x in range(15, 23): P(x, 24, a)
        for x in list(range(13, 18)) + list(range(20, 25)): P(x, 25, a)
        for (x, y) in [(12, 26), (13, 26), (24, 26), (25, 26)]: P(x, y, b2 if m == "white" else a)
        if m == "thick":
            P(12, 25, a); P(25, 25, a); P(16, 24, b2); P(21, 24, b2)

    if c.get("glasses"):
        for (x0, y0, x1, y1) in [(11, 13, 16, 17), (21, 13, 26, 17)]:
            frame_ring(s, x0 + OX, y0 + OY, x1 + OX, y1 + OY)
        for x in range(17, 21): P(x, 14, FRAME)
    s.line(1, 51, 38, 51, INK)                                    # bottom edge like the women
    s.outline(INK, where="outside")
    return save(s, name)


# =========================================================== cast
def sar(base, hs=12):
    return ramp(base, 3, hue_shift=hs)


WOMEN = {
    "didi":    dict(skin="medium", saree=sar("#2E4A8B"), border=GOLD[1], blouse="#F2B705"),
    "lakshmi": dict(skin="light", saree=sar("#8E2443"), border=GOLD[1], blouse="#3D6B35", nath=True, sindoor=True),
    "kamla":   dict(skin="deep", saree=sar("#C9A227", 16), border="#8E2443", blouse="#8E2443", hair="grey",
                    glasses=True, eyes="happy", lines=True, bindi="dot"),
    "priya":   dict(skin="light", saree=sar("#E07B39", 14), border="#C62828", blouse="#2E4A8B", eyes="lashes",
                    bindi="dot", bindi_col="#2B1D14", stud=True),
    "sunita":  dict(skin="medium", saree=sar("#3D6B35"), border="#F2B705", blouse="#D9822B", bindi="tear"),
}
MEN = {
    "ramesh": dict(skin="medium", hairstyle="short", mustache="thin", kurta="#2F7F7A", blush=True),
    "mohan":  dict(skin="deep", hairstyle="pagdi", mustache="thick", kurta="#EDE3CF", button="#C62828"),
    "hari":   dict(skin="light", hairstyle="bald", hair="white", mustache="white", glasses=True,
                   wrinkles=True, kurta="#C9A227"),
    "arjun":  dict(skin="deep", hairstyle="side", kurta="#3D6B35", gamcha=True, beard=True, mustache="thin"),
}

if __name__ == "__main__":
    for n, c in WOMEN.items():
        print(n, woman(n, c).stats(print_=False)["colors_used"], "colors")
    for n, c in MEN.items():
        print(n, man(n, c).stats(print_=False)["colors_used"], "colors")
