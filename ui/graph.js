// A commit graph as a vessel system, laid out from Git's own data. See "What the blood means" in DESIGN.md.
// Newest commit first, as `git log` prints it. Colours come from CSS custom properties, see `style`.
import { vessel, sample, lump, rng } from "./vessel.js";

const ROW = 40, LANE = 34, LEFT = 26, TOP = 28;
const esc = (s) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);

export const parse = (text) =>
  text.split("\n").filter(Boolean).map((l) => {
    const [id, parents = "", refs = "", subject = ""] = l.split("\t");
    return { id, parents: parents.split(" ").filter(Boolean), refs: refs.split(", ").filter(Boolean), subject };
  });

/** Gives each commit a row and a lane, and each parent link the lane it runs in. */
export function layout(commits) {
  const row = new Map(commits.map((c, i) => [c.id, i]));
  const lanes = []; // what each lane is waiting for
  const lane = new Map(), links = [];
  const free = () => { const i = lanes.indexOf(null); return i < 0 ? lanes.length : i; };
  commits.forEach((c, i) => {
    let at = lanes.indexOf(c.id);
    if (at < 0) at = free();
    lanes.forEach((w, k) => { if (w === c.id) lanes[k] = null; });
    lane.set(c.id, at);
    lanes[at] = null;
    c.parents.forEach((p, n) => {
      if (n === 0) { lanes[at] = p; links.push({ from: i, to: row.get(p), a: at, p, via: at }); return; }
      let via = lanes.indexOf(p);
      if (via < 0) { via = free(); lanes[via] = p; }
      links.push({ from: i, to: row.get(p), a: at, p, via, merge: true });
    });
  });
  for (const l of links) { l.b = lane.get(l.p) ?? l.via; l.to ??= commits.length; }
  return { lane, links, width: Math.max(...lane.values(), ...links.map((l) => l.via)) + 1 };
}

export function graph(commits, { width = 760 } = {}) {
  const { lane, links, width: lanes } = layout(commits), rand = rng(3);
  const X = (l) => LEFT + l * LANE, Y = (r) => TOP + r * ROW;
  const main = 0, text = X(lanes) + 4, H = TOP + commits.length * ROW;
  // The trunk is wide; a branch widens with the commits it carries.
  const load = {};
  commits.forEach((c) => (load[lane.get(c.id)] = (load[lane.get(c.id)] ?? 0) + 1));
  const w = (l) => (l === main ? 20 : Math.min(15, 9 + 2 * Math.log2(load[l] ?? 1)));
  // Inner lanes pass over outer ones, wall and all, so that a crossing never looks like a join.
  // Joins are opened again afterwards, with a short mouth drawn over the wall.
  const wall = {}, lumen = {}, mouths = [];
  const mouth = (points, lane, size) => {
    const n = points.findIndex(([x]) => Math.abs(x - X(lane)) > w(lane) / 2 + 4);
    const cut = points.slice(0, n < 0 ? undefined : n + 1).map(([x, y]) => [x, y]);
    if (cut.length > 1) mouths.push(vessel([cut[0], ...cut.slice(1).map(([x, y], i) => [...cut[i], x, y, x, y])], () => size, { steps: 1, cap: false }));
  };
  for (const l of links) {
    const [x0, xv, x1, y0, y1] = [X(l.a), X(l.via), X(l.b), Y(l.from), Y(l.to)], p = [[x0, y0]];
    const reach = Math.min(ROW, (y1 - y0) * 0.5);
    let y = y0;
    if (xv !== x0) { p.push([x0, y + reach * 0.75, xv, y + reach * 0.35, xv, y + reach]); y += reach; }
    const end = xv === x1 ? y1 : y1 - reach;
    if (end > y) p.push([xv, y, xv, end, xv, end]);
    if (xv !== x1) p.push([xv, y1 - reach * 0.35, x1, y1 - reach * 0.75, x1, y1]);
    const size = w(l.via);
    (wall[l.via] ??= []).push(vessel(p, () => size + 5));
    (lumen[l.via] ??= []).push(vessel(p, () => size));
    if (xv !== x0) mouth(sample(p, 40), l.a, size);
    if (xv !== x1) mouth(sample(p, 40).reverse(), l.b, size);
  }
  const red = (x, y, q, a = 0, s = 1) =>
    `<g transform="translate(${x} ${y}) rotate(${a})"><ellipse class="cell" rx="${q}" ry="${q * s}"/><ellipse class="dimple" rx="${q * 0.48}" ry="${q * 0.46 * s}"/></g>`;
  const white = (x, y, q) =>
    `<path class="white" d="${lump(x, y, q, rand, { n: 12, rough: 0.2 })}"/><g class="nucleus"><circle cx="${x - q * 0.3}" cy="${y - q * 0.1}" r="${q * 0.3}"/><circle cx="${x + q * 0.2}" cy="${y - q * 0.28}" r="${q * 0.28}"/><circle cx="${x + q * 0.16}" cy="${y + q * 0.24}" r="${q * 0.3}"/></g>`;
  const rows = commits.map((c, i) => {
    const x = X(lane.get(c.id)), y = Y(i), tag = c.refs.find((r) => r.startsWith("tag: "));
    const q = lane.get(c.id) === main ? 8 : 6.5;
    const names = c.refs.map((r) => r.replace(/^HEAD -> |^tag: /, "")).join(", ");
    return `<g class="row"><title>${esc(`${c.id} ${c.subject}`)}</title>${tag ? white(x, y, 13) : red(x, y, c.parents.length > 1 ? q + 2.5 : q)}` +
      `<text class="hash" x="${text}" y="${y + 5}">${esc(c.id)}</text><text class="subject" x="${text + 84}" y="${y + 5}">${esc(c.subject)}</text>` +
      (names ? `<text class="ref" x="${width - 12}" y="${y + 5}" text-anchor="end">${esc(names)}</text>` : "") + `</g>`;
  });
  const vessels = Object.keys(wall).sort((a, b) => b - a)
    .map((k) => `<path class="wall" d="${wall[k].join("")}"/><path class="lumen" d="${lumen[k].join("")}"/>`).join("");
  return `<svg class="graph" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${H}" role="img" aria-label="Commit graph">` +
    `<style>${style}</style>${vessels}<path class="lumen" d="${mouths.join("")}"/>${rows.join("")}</svg>`;
}

export const style = `
.graph{font-family:var(--sans,system-ui,sans-serif);font-size:15px}
.wall{fill:var(--graph-wall,#8f0a20)}.lumen{fill:var(--graph-lumen,#3a0510)}
.cell{fill:var(--graph-cell,#ff5257)}.dimple{fill:var(--graph-dimple,#c40f27)}
.white{fill:var(--graph-white,#ffe1da)}.nucleus{fill:var(--graph-nucleus,#6f3f98)}
.subject{fill:var(--ink,#3a0510);font-weight:500}.hash{fill:var(--muted,#8a2c3a);font-family:var(--mono,ui-monospace,monospace);font-size:13px}
.ref{fill:var(--act,#cf0f27);font-weight:650;font-size:13px}`;
