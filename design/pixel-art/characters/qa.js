// Codixel QA + one preview sheet for the busts (references on the sheet, per codixel rules).
const path = require("path");
const P = require(process.env.CODIXEL || "../../../.tools/codixel/core/pixel.js");
const O = (f) => path.join(__dirname, "out", f);
const ref = (f, w) => P.resize(P.trim(P.load(path.join(__dirname, "ref", f)), 0), w);
const women = ["didi", "lakshmi", "kamla", "priya", "sunita"], men = ["ramesh", "mohan", "hari", "arjun"];
const items = [{ buf: ref("bust_cartoon.png", 80), label: "ref", scale: 3 }];
const check = (n) => {
  const b = P.load(O(n + ".png")), e = P.edgeCheck(b);
  console.log(n.padEnd(8), "nubs", e.nubs.length, "strips", e.strips.length, "holes", e.holes.length, "colors", P.colorCount(b).length);
  return b;
};
for (const n of women) items.push({ buf: check(n), label: n, scale: 6 });
items.push({ buf: ref("bust_oldman.png", 80), label: "ref", scale: 3 });
for (const n of men) items.push({ buf: check(n), label: n, scale: 6 });
items.push({ buf: P.load(O("didi.png")), label: "1x", scale: 1 });
for (const n of [...women.slice(1), ...men]) items.push({ buf: P.load(O(n + ".png")), label: "", scale: 1 });
P.save(P.sheet(items, { cols: 6, gap: 12 }), path.join(__dirname, "preview.png"));
console.log("preview.png");
