// Codixel QA + preview sheet for the item sprites.
// node qa.js  -> prints edgeCheck / colorCount per sprite, writes preview.png
const path = require("path");
const P = require(process.env.CODIXEL || "../../../.tools/codixel/core/pixel.js");

const names = ["jar", "jar_lemon", "coin", "diya", "gullak", "parcel", "star", "tin", "papad", "mic", "speaker", "warn", "sun", "shield"];
const out = path.join(__dirname, "out");
const items = [];
for (const n of names) {
  const b = P.load(path.join(out, n + ".png"));
  const e = P.edgeCheck(b);
  const cc = P.colorCount(b);
  const top = cc[0];
  console.log(n.padEnd(7), "colors", String(cc.length).padStart(2),
    "| nubs", e.nubs.length, "strips", e.strips.length, "holes", e.holes.length,
    "| biggest", top ? `${(top.share * 100).toFixed(0)}%` : "-");
  items.push({ buf: b, label: n, scale: 8 });
}
// 1x row so the 1x read test is on the same sheet
for (const n of names) items.push({ buf: P.load(path.join(out, n + ".png")), label: n + " 1x", scale: 2 });
P.save(P.sheet(items, { cols: 7, gap: 10 }), path.join(__dirname, "preview.png"));
console.log("preview.png written");
