// Codixel: turn the women's cartoon reference into a 40px bust (raw_bust40.png) + preview sheet.
const path = require("path");
const P = require(process.env.CODIXEL || "../../../.tools/codixel/core/pixel.js");
const R = (f) => path.join(__dirname, "ref", f);

function pixelate(file, width, colors) {
  const b = P.trim(P.load(R(file)), 0);
  // quantize at full size so small details (eyes, bindi) survive, then shrink with mode
  const q = P.quantize(b, colors, { dither: false });
  let out = P.resize(q.buf, width, { mode: true });
  out = P.cleanup(out, { tol: 20 });
  return P.smoothEdge(out);
}

const ref = P.trim(P.load(R("bust_cartoon.png")), 0);
const items = [{ buf: P.resize(ref, 96), label: "ref", scale: 2 }];
for (const w of [28, 34, 40]) items.push({ buf: pixelate("bust_cartoon.png", w, 10), label: `bust ${w}`, scale: 6 });
P.save(P.sheet(items, { cols: 4, gap: 12 }), path.join(__dirname, "step1_sizes.png"));
P.save(pixelate("bust_cartoon.png", 40, 10), path.join(__dirname, "raw_bust40.png"));
console.log("raw_bust40.png");
