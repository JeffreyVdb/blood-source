// The blood-source mark: a red blood cell with Git's branch cut through it as a vein.
// `node design/mark.mjs` writes the SVGs in ui/brand/; design/mark.sh also makes the bitmaps.
import { writeFileSync } from "node:fs";
import { vessel } from "../ui/vessel.js";

const SCARLET = "#cf0f27", BLUSH = "#ffe1da";
const at = (n) => new URL(`../ui/brand/${n}`, import.meta.url);

// Trunk and branch share their first stretch, so that they fork without a corner.
const vein = [
  vessel([[14, 1], [19, 11, 27, 15, 27.5, 28], [28, 37, 27, 41, 27, 48]], (t) => 11 - 5.4 * t),
  vessel([[14, 1], [19, 11, 23, 15, 29, 21], [35, 27, 45, 26, 45.5, 38]], (t) => 11 - 6 * t),
];
const node = (x, y, q) => `M${x - q} ${y}a${q} ${q} 0 1 0 ${2 * q} 0a${q} ${q} 0 1 0 ${-2 * q} 0Z`;
const branch = [...vein, node(27, 48.5, 7), node(45.5, 38, 7)].join("");
// A cell is never a perfect circle.
const cell = "M32 1.500C48.700 1.300 62.700 15.300 62.500 32 62.700 49 49 62.700 32 62.500 15.200 62.700 1.200 49 1.500 32 1.300 15.200 15.300 1.300 32 1.500Z";

const file = (name, view, body) =>
  writeFileSync(at(name), `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${view}">${body}</svg>\n`);
const mark = (disc, cut) => `<clipPath id="c"><path d="${cell}"/></clipPath><path fill="${disc}" d="${cell}"/><path clip-path="url(#c)" fill="${cut}" d="${branch}"/>`;

file("favicon.svg", "0 0 64 64", mark(SCARLET, BLUSH));
file("mark-on-scarlet.svg", "0 0 64 64", mark(BLUSH, SCARLET));
// One colour, the vein is a hole: takes the colour of the text around it.
file("mark-mono.svg", "0 0 64 64", `<mask id="m"><path fill="#fff" d="${cell}"/><path d="${branch}"/></mask><path fill="currentColor" mask="url(#m)" d="${cell}"/>`);
// Home screens cut their own shape, so the ground runs to the edge and the cell stays in the safe middle.
file("app-icon.svg", "-16 -16 96 96", `<path fill="${SCARLET}" d="M-16-16h96v96h-96z"/>${mark(BLUSH, SCARLET)}`);
