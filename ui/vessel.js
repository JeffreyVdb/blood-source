// Drawing primitives for blood-source artwork: tapered vessels and cells, as SVG strings. No dependencies.
const r = (n) => Math.round(n * 10) / 10;

/**
 * Deterministic random numbers, so every build draws the same picture. This is mulberry32 by Tommy
 * Ettinger, who gave it to the public domain (CC0 1.0), in the form in which it is known in JavaScript:
 * https://gist.github.com/tommyettinger/46a874533244883189143505d203312c
 */
export function rng(seed) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Points along cubic segments. `p` is [[x,y], [c1x,c1y,c2x,c2y,x,y], ...]. */
export function sample(p, steps = 24) {
  let [x0, y0] = p[0];
  const out = [[x0, y0]];
  for (const [a, b, c, d, x, y] of p.slice(1)) {
    for (let i = 1; i <= steps; i++) {
      const t = i / steps, u = 1 - t;
      const k = [u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t];
      out.push([k[0] * x0 + k[1] * a + k[2] * c + k[3] * x, k[0] * y0 + k[1] * b + k[2] * d + k[3] * y]);
    }
    [x0, y0] = [x, y];
  }
  return out;
}

/** A vessel: the outline of a curve whose width changes along its length. `w` is a function of 0..1. */
export function vessel(p, w, { steps = 24, cap = true } = {}) {
  const pts = sample(p, steps), n = pts.length - 1, L = [], R = [];
  pts.forEach(([x, y], i) => {
    const [ax, ay] = pts[Math.max(0, i - 1)], [bx, by] = pts[Math.min(n, i + 1)];
    const len = Math.hypot(bx - ax, by - ay) || 1, h = w(i / n) / 2;
    const nx = (-(by - ay) / len) * h, ny = ((bx - ax) / len) * h;
    L.push([x + nx, y + ny]);
    R.push([x - nx, y - ny]);
  });
  const line = (a) => a.map(([x, y]) => `${r(x)} ${r(y)}`).join("L");
  const arc = (h, [x, y]) => (cap && h > 0.2 ? `A${r(h)} ${r(h)} 0 0 0 ${r(x)} ${r(y)}` : `L${r(x)} ${r(y)}`);
  R.reverse();
  return `M${line(L)}${arc(w(1) / 2, R[0])}L${line(R)}${arc(w(0) / 2, L[0])}Z`;
}

/** A closed lumpy outline through points at varying radius: white cells, nuclei, clots. */
export function lump(cx, cy, rad, rand, { n = 11, rough = 0.12 } = {}) {
  const p = Array.from({ length: n }, (_, i) => {
    const a = (i / n) * 2 * Math.PI, q = rad * (1 - rough / 2 + rand() * rough);
    return [cx + Math.cos(a) * q, cy + Math.sin(a) * q];
  });
  const at = (i) => p[(i + n) % n];
  let d = `M${r(p[0][0])} ${r(p[0][1])}`;
  for (let i = 0; i < n; i++) {
    const [a, b, c, e] = [at(i - 1), at(i), at(i + 1), at(i + 2)];
    d += `C${r(b[0] + (c[0] - a[0]) / 6)} ${r(b[1] + (c[1] - a[1]) / 6)} ${r(c[0] - (e[0] - b[0]) / 6)} ${r(c[1] - (e[1] - b[1]) / 6)} ${r(c[0])} ${r(c[1])}`;
  }
  return d + "Z";
}

/** A lane change that leaves and joins along the direction of flow, as real branches do. */
export const bend = (x0, y0, x1, y1, k = 0.55) => [x0, y0 + (y1 - y0) * k, x1, y1 - (y1 - y0) * k, x1, y1];
