// Draws the artery of the landing page into ui/index.html, between the two <!-- artery --> marks.
// The middle of the artery is x = 0; CSS puts it where the page wants it and scales it with --k.
import { readFileSync, writeFileSync } from "node:fs";
import { vessel, sample, lump, rng } from "../ui/vessel.js";

const page = new URL("../ui/index.html", import.meta.url), rand = rng(11);
const n = (x) => Math.round(x * 10) / 10;
const wobble = (w, a = 0.05) => (t) => { const v = typeof w === "function" ? w(t) : w; return v * (1 + a * Math.sin(t * 19 + v) + a * 0.7 * Math.sin(t * 43)); };

// Lanes and rows of the example history
const L = -122, R = 132, W = 74;
const commits = [[0, 150, "tag"], [0, 224], [0, 296], [R, 362], [L, 430], [R, 496], [0, 570], [0, 642]];
const top = [[250, -260], [190, -120, 0, -60, 0, 90], [0, 300, 0, 500, 0, 700]];
const side = [[1700, -30], [1100, 10, 700, -40, 330, 0], [120, 24, 0, 20, 0, 110], [0, 300, 0, 500, 0, 700]];
const paths = {
  right: [[0, 678], [0, 600, R, 610, R, 500], [R, 460, R, 420, R, 380], [R, 290, 0, 300, 0, 210]],
  left: [[0, 598], [0, 530, L, 530, L, 440], [L, 436, L, 430, L, 424], [L, 350, 0, 360, 0, 282]],
  westward: [[0, 640], [-10, 800, -150, 800, -330, 822], [-620, 860, -760, 760, -1000, 800], [-1250, 840, -1500, 780, -1700, 810]],
  eastward: [[0, 640], [10, 790, 170, 800, 330, 790], [560, 776, 640, 850, 860, 830], [1100, 806, 1400, 880, 1700, 840]],
  twig1: [[-300, 818], [-420, 790, -470, 730, -590, 740], [-700, 750, -760, 700, -960, 660]],
  twig2: [[330, 790], [470, 780, 560, 700, 700, 690], [860, 680, 980, 740, 1200, 700]],
};
const widths = { right: 46, left: 40, westward: (t) => 60 - 34 * t, eastward: (t) => 62 - 34 * t, twig1: (t) => 32 * (1 - t) + 4, twig2: (t) => 30 * (1 - t) + 5 };
const shape = (list, extra) => list.map(([p, w]) => vessel(p, (t) => wobble(w)(t) + extra, { steps: 32 })).join("");
const layers = (list) =>
  `<path fill="#8f0a20" d="${shape(list, 26)}"/><path fill="#ffe1da" d="${shape(list, 7)}"/><path fill="#3a0510" d="${shape(list, 1)}"/>`;
const body = Object.keys(paths).map((k) => [paths[k], widths[k]]);

const red = (x, y, q, s, a) =>
  `<g transform="translate(${n(x)} ${n(y)}) rotate(${n(a)})"><ellipse cy="${n(q * 0.13)}" rx="${n(q)}" ry="${n(q * s)}" fill="#a50d22"/><ellipse rx="${n(q)}" ry="${n(q * s)}" fill="#ff5257"/>` +
  `<ellipse cx="${n(q * 0.04)}" cy="${n(q * 0.03)}" rx="${n(q * 0.54)}" ry="${n(q * 0.5 * s)}" fill="#c40f27"/><path d="M${n(-q * 0.76)} ${n(-q * 0.18 * s)}A${n(q * 0.8)} ${n(q * 0.8 * s)} 0 0 1 ${n(-q * 0.08)} ${n(-q * 0.77 * s)}" fill="none" stroke="#ffa39d" stroke-width="${n(q * 0.1)}" stroke-linecap="round"/></g>`;
const white = (x, y, q) =>
  `<path fill="#ffc4ba" d="${lump(x, y + q * 0.07, q * 1.02, rand, { n: 15, rough: 0.12 })}"/><path fill="#ffe1da" d="${lump(x, y, q, rand, { n: 15, rough: 0.12 })}"/>` +
  `<g fill="#6f3f98"><path d="${lump(x - q * 0.3, y + q * 0.22, q * 0.3, rand, { n: 9 })}"/><path d="${lump(x + q * 0.04, y - q * 0.34, q * 0.3, rand, { n: 9 })}"/><path d="${lump(x + q * 0.36, y + q * 0.2, q * 0.28, rand, { n: 9 })}"/>` +
  `<path fill="none" stroke="#6f3f98" stroke-width="${n(q * 0.26)}" stroke-linecap="round" d="M${n(x - q * 0.28)} ${n(y + q * 0.2)}L${n(x + q * 0.02)} ${n(y - q * 0.28)}M${n(x - q * 0.08)} ${n(y)}L${n(x + q * 0.34)} ${n(y + q * 0.18)}"/></g>`;

// Cells at rest in the side vessels
let rest = "";
for (const [k, count] of [["westward", 26], ["eastward", 26], ["twig1", 9], ["twig2", 9]]) {
  const pts = sample(paths[k], 40);
  for (let i = 0; i < count; i++) {
    const t = Math.min(0.97, 0.1 + ((i + rand() * 0.4) / count) * 0.9), [x, y] = pts[Math.floor(t * (pts.length - 1))], q = widths[k](t) * (0.2 + rand() * 0.13);
    if (q > 2.2) rest += red(x, y + (rand() - 0.5) * q * 0.8, q, 0.45 + rand() * 0.35, -30 + rand() * 60);
  }
}
// Cells that drift up the artery, towards the newest commit. One round takes as long for all of them.
const up = "M0 690C0 500 0 300 0 90C0 -60 190 -120 250 -260";
const drift = Array.from({ length: 9 }, (_, i) => {
  const q = 8 + rand() * 6, off = (rand() - 0.5) * 34;
  return `<g class="drift" style="--at:${n((i / 9) * 100)}%;--late:${n((-i / 9) * 64)}s"><g transform="translate(0 ${n(off)})">${red(0, 0, q, 0.5 + rand() * 0.35, rand() * 180)}</g></g>`;
}).join("");
const nodes = commits.map(([x, y, tag]) => (tag ? white(x, y, 40) : red(x, y, x ? (x < 0 ? 16 : 19) : 29, 0.86, -18 + rand() * 36))).join("");
const leaders = commits.map(([x, y, tag]) => `<path d="M${x + (tag ? 52 : x ? 32 : 48)} ${y}H208"/>`).join("");
const loose = [[-570, 630, 56, 0.62, -28], [-300, 610, 28, 0.6, 24], [610, 210, 62, 0.64, -30], [560, 480, 24, 0.6, 20], [-1010, 520, 50, 0.6, 15], [900, 420, 88, 0.6, -20], [1080, 90, 40, 0.6, 30], [-1150, 250, 70, 0.6, -25]]
  .map((c) => red(...c)).join("") + white(600, 600, 42) + white(-1050, 700, 38);

const svg = `<svg class="artery" viewBox="-1700 -260 3400 1360" aria-hidden="true" focusable="false">
<g class="loose">${loose}</g>
<g class="from-top">${layers([...body, [top, W]])}</g><g class="from-side">${layers([...body, [side, W]])}</g>
<g>${rest}</g><g class="drifting" style="--way:path('${up}')">${drift}</g>
<g>${nodes}</g><g class="leaders" fill="none" stroke="#fff3ee" stroke-width="2" stroke-linecap="round" stroke-dasharray=".1 7">${leaders}</g>
</svg>`;
const html = readFileSync(page, "utf8");
writeFileSync(page, html.replace(/(<!-- artery -->)[\s\S]*?(<!-- \/artery -->)/, (_, a, b) => `${a}\n${svg}\n${b}`));
