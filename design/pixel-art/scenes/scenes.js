// Shop-growth scenes (128x96) built with codixel; seller sprite from pixel-art-studio.
// node scenes.js -> out/stage1.png, stage2.png, stage3.png (+@4x) and preview.png
const path = require("path"), fs = require("fs");
const P = require(process.env.CODIXEL || "../../../.tools/codixel/core/pixel.js");
const OUT = path.join(__dirname, "out"); fs.mkdirSync(OUT, { recursive: true });

const W = 128, H = 96, GROUND = 86;
const hex = (h) => P.rgb(parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16));
const INK = hex("#2B1D14");
// every ramp hue-shifted (dark -> light)
const SKY = P.hueRamp(4, { hue: 205, shift: 18, sat: 0.42, light: [0.6, 0.86] }).reverse();
const WOOD = P.hueRamp(4, { hue: 26, shift: 22, sat: 0.5, light: [0.16, 0.52] });
const EARTH = P.hueRamp(4, { hue: 30, shift: 20, sat: 0.34, light: [0.3, 0.62] });
const MUD = P.hueRamp(4, { hue: 28, shift: 18, sat: 0.38, light: [0.38, 0.72] });
const STRAW = P.hueRamp(4, { hue: 44, shift: 18, sat: 0.55, light: [0.3, 0.72] });
const LEAF = P.hueRamp(4, { hue: 105, shift: 30, sat: 0.4, light: [0.18, 0.5] });
const BARK = P.hueRamp(3, { hue: 25, shift: 15, sat: 0.3, light: [0.18, 0.36] });
const RED = [hex("#8E1B1B"), hex("#C62828"), hex("#E25A4A")];
const GOLD = [hex("#C48F00"), hex("#F2B705"), hex("#FFD966")];
const IRON = [hex("#2F3240"), hex("#5B6378")];
const CREAM = hex("#FBF1DC"), WHITE = hex("#FFF8EE");
const PICKLE = [hex("#9E3412"), hex("#DA5A1B")];
const LEMON = [hex("#B58A00"), hex("#F2C230")];
const HAZE = SKY[0];
// P.mix wants [r,g,b] arrays; these helpers work on packed colours
const unpack = (c) => [c & 255, (c >>> 8) & 255, (c >>> 16) & 255];
const mixU = (a, b, u) => P.col(P.mix(unpack(a), unpack(b), u));
const LEAF_FAR = LEAF.map((c) => mixU(c, HAZE, 0.45)), BARK_FAR = BARK.map((c) => mixU(c, HAZE, 0.45));

function backdrop(b) {
  P.sky(b, { cols: SKY, y0: 0, y1: H, dither: 0.04 });
  for (const [x, s] of [[10, 3], [40, 5], [76, 9], [110, 4]])
    P.tree(b, { x, base: 64, h: 22, rx: 11, ry: 10, cols: LEAF_FAR, bark: BARK_FAR, seed: s });
}

function ground(b, y0 = GROUND - 14) {
  const ht = (x, y) => P.fbm(x * 0.18, y * 0.35, 3, 7) * 0.35;
  P.surface(b, { height: ht, cols: EARTH, y0, y1: H, relief: 3, ambient: 0.45 });
}

// outline every opaque pixel of a small prop drawn into its own buffer, then stamp it
function prop(w, h, draw) {
  const t = new P.Buf(w, h);
  draw(t);
  return P.outline(t, INK);
}
const miniJar = (pick = PICKLE, lid = RED) => prop(6, 8, (t) => {
  t.rect(0, 0, 6, 2, lid[1]); t.pset(0, 0, lid[2]); t.rect(4, 0, 6, 2, lid[0]);
  t.rect(0, 2, 6, 8, pick[1]); t.rect(4, 2, 6, 8, pick[0]); t.rect(0, 3, 1, 7, WHITE);
  t.rect(1, 4, 5, 6, CREAM);
});
const miniTin = () => prop(5, 7, (t) => {
  t.rect(0, 0, 5, 2, GOLD[1]); t.rect(3, 0, 5, 2, GOLD[0]);
  t.rect(0, 2, 5, 7, RED[1]); t.rect(0, 2, 1, 7, RED[2]); t.rect(4, 2, 5, 7, RED[0]);
});
const papadStack = () => prop(9, 4, (t) => {
  t.rect(1, 0, 8, 1, STRAW[3]); t.rect(0, 1, 9, 4, STRAW[2]); t.rect(0, 2, 9, 3, STRAW[1]);
  t.pset(3, 0, STRAW[0]); t.pset(6, 0, STRAW[0]);
});

function planks(b, x0, y0, x1, y1, vertical = false) {
  P.surface(b, { height: (x, y) => P.fbm((vertical ? y : x) * 0.05, (vertical ? x : y) * 0.9, 2, 3) * 0.4, cols: WOOD, x0, y0, x1, y1, relief: 2, ambient: 0.5 });
  if (vertical) for (let x = x0 + 7; x < x1; x += 8) b.rect(x, y0, x + 1, y1, WOOD[0]);
  else for (let y = y0 + 4; y < y1; y += 5) b.rect(x0, y, x1, y + 1, WOOD[0]);
}

// ------------------------------------------------------------ stage 1: home kitchen
function stage1() {
  const b = new P.Buf(W, H);
  backdrop(b);
  // mud house wall + thatch roof
  P.surface(b, { height: (x, y) => P.fbm(x * 0.12, y * 0.12, 3, 11) * 0.5, cols: MUD, x0: 0, y0: 16, x1: 84, y1: GROUND - 10, relief: 2, ambient: 0.5 });
  P.surface(b, { height: (x, y) => Math.sin(x * 1.3) * 0.3 + P.fbm(x * 0.4, y * 0.2, 2, 5) * 0.4, cols: STRAW, x0: 0, y0: 8, x1: 88, y1: 18, relief: 3, ambient: 0.4 });
  for (let x = 1; x < 88; x += 3) b.rect(x, 18, x + 1, 20 + ((x * 7) % 3), STRAW[1]);   // thatch fringe
  b.rect(0, 18, 88, 19, STRAW[0]);
  b.rect(12, 34, 28, GROUND - 10, WOOD[0]); b.rect(14, 36, 26, GROUND - 10, WOOD[1]);    // doorway
  b.rect(19, 36, 20, GROUND - 10, WOOD[0]);
  b.rect(46, 34, 58, 44, WOOD[0]); b.rect(47, 35, 57, 43, hex("#3A2A20"));               // window
  b.rect(52, 35, 53, 43, WOOD[1]);
  ground(b);
  // chatai mat in perspective, woven checker
  const mat = [[28, 78], [84, 78], [90, 90], [22, 90]];
  const m = new P.Buf(W, H); m.poly(mat, STRAW[2]);
  for (let y = 78; y < 90; y++) for (let x = 20; x < 92; x++)
    if (m.get(x, y)) b.pset(x, y, ((x >> 1) + (y >> 1)) % 2 ? STRAW[2] : STRAW[1]);
  b.line(22, 90, 90, 90, STRAW[0]);
  b.sprite(miniJar(), 38, 71); b.sprite(miniJar(LEMON, GOLD), 47, 72);
  b.sprite(papadStack(), 60, 77);
  return b;
}

// ------------------------------------------------------------ stage 2: the thela
function wheel(b, cx, cy, r) {
  b.ring(cx, cy, r - 1.5, 1.6, IRON[0]);
  b.ring(cx, cy, r - 2.6, 1, WOOD[1]);
  for (let k = 0; k < 8; k++) {
    const a = (k * Math.PI) / 4;
    b.line(cx, cy, cx + Math.cos(a) * (r - 2.5), cy + Math.sin(a) * (r - 2.5), WOOD[2]);
  }
  b.rect(cx - 1, cy - 1, cx + 2, cy + 2, IRON[0]); b.pset(cx - 1, cy - 1, IRON[1]);
}

function stage2() {
  const b = new P.Buf(W, H);
  backdrop(b);
  // far village houses in haze
  for (const [x, w, h] of [[2, 26, 16], [34, 20, 12], [60, 30, 18], [98, 28, 14]]) {
    const c = mixU(MUD[2], HAZE, 0.5), r = mixU(STRAW[1], HAZE, 0.5);
    b.rect(x, 62 - h, x + w, 62, c); b.rect(x - 2, 62 - h - 3, x + w + 2, 62 - h, r);
  }
  ground(b, 62);
  // canopy pole + striped umbrella
  const UX = 48;
  b.rect(UX - 1, 22, UX + 1, 58, WOOD[0]); b.rect(UX - 1, 22, UX, 58, WOOD[1]);
  for (let y = 12; y < 25; y++) {
    const half = 4 + (y - 12) * 2.9;
    for (let x = Math.round(UX - half); x <= Math.round(UX + half); x++) {
      const band = Math.floor(((x - UX) / Math.max(half, 1)) * 4 + 4) % 2;
      const shade = x > UX + half * 0.45;                      // right side away from the light
      b.pset(x, y, band ? (shade ? GOLD[0] : GOLD[1]) : (shade ? RED[0] : RED[1]));
    }
  }
  for (let x = UX - 38; x <= UX + 36; x += 6) b.rect(x, 25, x + 3, 27, RED[0]);    // scallops
  b.rect(UX - 1, 10, UX + 1, 12, GOLD[2]);                                          // finial
  // cart bed with products
  planks(b, 10, 58, 86, 66);
  b.rect(10, 58, 86, 59, WOOD[3]);
  b.rect(0, 61, 10, 63, WOOD[0]);                                   // handles
  b.rect(82, 66, 84, GROUND, WOOD[0]);                              // stand leg
  let x = 14;
  for (const s of [miniJar(), miniJar(LEMON, GOLD), miniTin(), miniJar(), miniTin(), miniJar(LEMON, GOLD), miniJar(), miniTin()]) {
    b.sprite(s, x, 59 - s.h); x += s.w + 1;
  }
  b.sprite(papadStack(), 70, 54);
  wheel(b, 44, 75, 12);
  return b;
}

// ------------------------------------------------------------ stage 3: the stall
function stage3() {
  const b = new P.Buf(W, H);
  backdrop(b);
  ground(b, 64);
  planks(b, 6, 24, 122, 66, true);                                  // back wall
  // signboard with her shop name
  b.rect(10, 2, 118, 17, INK); b.rect(11, 3, 117, 16, GOLD[1]); b.rect(11, 3, 117, 4, GOLD[2]);
  const name = "LAKSHMI ACHAR";
  const tw = name.length * 4 * 2 - 2;
  P.text(b, Math.round(64 - tw / 2) + 1, 6 + 1, name, GOLD[0], 2);
  P.text(b, Math.round(64 - tw / 2), 6, name, RED[0], 2);
  // striped awning with scallops + marigold toran
  for (let x = 4; x < 124; x++) {
    const c = ((x - 4) >> 3) % 2 ? WHITE : RED[1];
    b.rect(x, 17, x + 1, 24, c);
    if (((x - 4) % 8) < 6) b.pset(x, 24, c);
  }
  b.rect(4, 17, 124, 18, RED[0]);
  for (let x = 8; x < 122; x += 3) b.rect(x, 26 + (x % 2), x + 2, 28 + (x % 2), (x / 3) % 2 < 1 ? hex("#F28C1B") : GOLD[1]);
  // shelves with jars
  for (const sy of [40, 54]) {
    b.rect(10, sy, 118, sy + 2, WOOD[0]); b.rect(10, sy, 118, sy + 1, WOOD[3]);
    let x = 14;
    while (x < 112) {
      const k = ((x * 13) >> 3) % 3, s = k === 0 ? miniJar() : k === 1 ? miniJar(LEMON, GOLD) : miniTin();
      b.sprite(s, x, sy - s.h); x += s.w + 2;
    }
  }
  planks(b, 8, 66, 120, H);                                         // counter
  b.rect(6, 64, 122, 66, WOOD[3]); b.rect(6, 66, 122, 67, WOOD[0]);
  b.sprite(papadStack(), 22, 60); b.sprite(miniJar(), 34, 56); b.sprite(miniJar(LEMON, GOLD), 42, 56);
  return b;
}

const scenes = [["stage1", stage1()], ["stage2", stage2()], ["stage3", stage3()]];
const items = [];
for (const [n, b] of scenes) {
  P.save(b, path.join(OUT, n + ".png"));
  P.save(b.scaled(4), path.join(OUT, n + "@4x.png"));
  items.push({ buf: b, label: n, scale: 4 });
  console.log(n, "colors", P.colorCount(b).length);
}
for (const [n, b] of scenes) items.push({ buf: b, label: n + " 1x", scale: 1 });
P.save(P.sheet(items, { cols: 3, gap: 12 }), path.join(__dirname, "preview.png"));
