// Codixel: pixelate the old-man bust to the women's frame (40x52), then show it
const path = require("path");
const P = require(process.env.CODIXEL || "../../../.tools/codixel/core/pixel.js");
const R = (f) => path.join(__dirname, "ref", f);
const src = P.trim(P.load(R("bust_oldman.png")), 0);
const q = P.quantize(src, 9, { dither: false });
let o = P.resize(q.buf, 38, { mode: true });
o = P.cleanup(o, { tol: 20 });
o = P.smoothEdge(o);
P.save(o, path.join(__dirname, "raw_bust_oldman.png"));
P.save(P.sheet([{ buf: P.resize(src, 90), label: "ref", scale: 2 }, { buf: o, label: "raw", scale: 5 }], { cols: 2, gap: 12 }), path.join(__dirname, "preview_new.png"));
