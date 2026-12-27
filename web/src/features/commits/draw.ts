import { lump, rng } from '../../../../ui/vessel.js';
import { MOST_LANES, thickness, type Lanes, type Placed, type Strand, type Vessel } from './lanes';

/**
 * Draws some rows of the graph. DESIGN.md says what is what: "What the blood means" and "The Over
 * And Under Rule". Rows are drawn in blocks, so a block draws what runs into it and out of it too.
 */

export interface Look {
  /** The height of a row. */
  row: number;
  /** From one lane to the next. */
  lane: number;
  /** From the edge to the middle of the first lane. */
  left: number;
  /** This many lanes are drawn apart. Those beyond are one thin vessel with their number. */
  lanes: number;
}

const WALL = 4;
const FOLDED = 8;

/** The width of the column, with a place for the number of folded lanes if there can be any. */
export const columnWidth = (look: Look, used: number) =>
  used > look.lanes
    ? look.left + look.lanes * look.lane + 34
    : look.left + (Math.max(1, used) - 0.5) * look.lane + 10;

type Point = [number, number];
interface Curve {
  start: Point;
  a: Point;
  b: Point;
  end: Point;
}

const WHITE_SHAPE = lump(0, 0, 11, rng(3), { n: 12, rough: 0.2 });
const NUCLEUS: [number, number, number][] = [
  [-3.3, -1.1, 3.3],
  [2.2, -3.1, 3.1],
  [1.8, 2.6, 3.3],
];

export function drawGraph(
  svg: SVGSVGElement,
  { rows }: Lanes,
  first: number,
  count: number,
  look: Look,
  isRelease: (row: number) => boolean,
) {
  const at = (lane: number) => Math.min(lane, look.lanes);
  const x = (lane: number) => look.left + at(lane) * look.lane;
  const y = (row: number) => (row - first + 0.5) * look.row;
  const last = first + count - 1;
  const size = (vessel: Vessel, lane: number) =>
    at(lane) === look.lanes ? FOLDED : thickness(vessel);

  // All pieces of one vessel are one line, and it has a round end only where it really ends.
  const lines = new Map<Vessel, { lane: number; width: number; path: string; end: string }>();
  const line = (vessel: Vessel, lane: number) => {
    const known = lines.get(vessel);
    if (known) return known;
    const made = { lane: at(lane), width: size(vessel, lane), path: '', end: '' };
    lines.set(vessel, made);
    return made;
  };
  const mouths: { path: string; width: number }[] = [];
  const stubs: { path: string; width: number }[] = [];
  const folded: Vessel = { count: 1, isTrunk: false };

  const run = (strand: Strand, row: number) => {
    const isFolded = at(strand.lane) === look.lanes;
    const vessel = isFolded ? folded : strand.vessel;
    const into = line(vessel, strand.lane);
    const [x0, x1, y0, y1] = [x(strand.from), x(strand.to), y(row), y(row + 1)];
    if (isFolded && x0 === x1) return;
    const start = `${x0} ${y0}`;
    if (into.end !== start) into.path += `M${start}`;
    into.end = `${x1} ${y1}`;
    if (x0 === x1) {
      into.path += `V${y1}`;
      return;
    }
    const bend = (y1 - y0) * 0.55;
    const curve: Curve = { start: [x0, y0], a: [x0, y0 + bend], b: [x1, y1 - bend], end: [x1, y1] };
    into.path += `C${curve.a.join(' ')} ${curve.b.join(' ')} ${into.end}`;
    const width = into.width;
    if (strand.from !== strand.lane)
      mouths.push({ path: mouth(curve, widthAt(row, strand.from)), width });
    if (strand.to !== strand.lane || strand.joins)
      mouths.push({ path: mouth(reversed(curve), widthAt(row + 1, strand.to)), width });
  };
  /** How wide the vessel is that another one joins, which decides how far its wall is open. */
  const widthAt = (row: number, lane: number) => {
    const placed = rows[row];
    if (at(lane) === look.lanes) return FOLDED;
    if (placed?.lane === lane) return thickness(placed.vessel);
    const other = placed?.strands.find((strand) => strand.lane === lane);
    return other ? thickness(other.vessel) : FOLDED;
  };

  const cells: Node[] = [];
  let shown = 0;
  for (let row = Math.max(0, first - 1); row <= Math.min(last, rows.length - 1); row += 1) {
    const placed = rows[row];
    if (!placed) continue;
    const [cx, cy] = [x(placed.lane), y(row)];
    const isFolded = at(placed.lane) === look.lanes;
    if (row >= first) {
      if (placed.isCutAbove)
        stubs.push({ path: `M${cx} ${cy - look.row / 2}V${cy}`, width: thickness(placed.vessel) });
      // Where nothing leads here from above it begins, with a round end.
      const own = line(isFolded ? folded : placed.vessel, placed.lane);
      if (own.end !== `${cx} ${cy}`) own.path += `M${cx} ${cy}h0`;
      own.end = `${cx} ${cy}`;
      if (isRelease(row)) cells.push(white(cx, cy));
      else {
        const radius = isFolded ? 4 : placed.vessel.isTrunk ? 6.5 : 4.5;
        cells.push(red(cx, cy, radius + (placed.isMerge ? 2.5 : 0)));
      }
    }
    for (const strand of placed.strands) run(strand, row);
    const { passing, all } = foldedAt(placed, look.lanes);
    if (passing > 0) {
      const into = line(folded, look.lanes);
      const from = `${x(look.lanes)} ${cy}`;
      if (into.end !== from) into.path += `M${from}`;
      into.end = `${x(look.lanes)} ${y(row + 1)}`;
      into.path += `V${y(row + 1)}`;
    }
    if (row >= first && all !== shown) {
      if (all > 0) cells.push(number(x(look.lanes) + 9, cy, all));
      shown = all;
    }
  }

  const all = document.createDocumentFragment();
  // The inner ones last: they pass over the outer ones with their walls whole.
  const sorted = [...lines.entries()].filter(([, { path }]) => path);
  sorted.sort(([, a], [, b]) => b.lane - a.lane);
  for (const [, { path, width }] of sorted) {
    all.append(stroke('wall', path, width + WALL), stroke('lumen', path, width));
  }
  for (const { path, width } of stubs)
    all.append(stroke('wall flat', path, width + WALL), stroke('lumen flat', path, width));
  for (const { path, width } of mouths) all.append(stroke('lumen flat', path, width));
  all.append(...cells);
  svg.replaceChildren(all);
}

/** How many vessels are folded below a row, and how many of them run on without a turn. */
function foldedAt({ strands, beyond }: Placed, lanes: number) {
  let passing = beyond;
  let all = beyond;
  for (const { lane, from, to, joins } of strands) {
    if (lane >= MOST_LANES) passing -= 1;
    else if (lane >= lanes && !joins) {
      all += 1;
      if (from >= lanes && to >= lanes) passing += 1;
    }
  }
  return { passing, all };
}

const reversed = ({ start, a, b, end }: Curve): Curve => ({ start: end, a: b, b: a, end: start });

const STEPS = 24;
/** The beginning of a curve, until it has left the vessel that it comes from. */
function mouth({ start, a, b, end }: Curve, width: number): string {
  let path = `M${start.join(' ')}`;
  for (let step = 1; step <= STEPS; step += 1) {
    const t = step / STEPS;
    const u = 1 - t;
    const [x, y] = [0, 1].map(
      (axis) =>
        u * u * u * (start[axis] ?? 0) +
        3 * u * u * t * (a[axis] ?? 0) +
        3 * u * t * t * (b[axis] ?? 0) +
        t * t * t * (end[axis] ?? 0),
    ) as Point;
    path += `L${x.toFixed(1)} ${y.toFixed(1)}`;
    if (Math.abs(x - start[0]) > width / 2 + WALL) break;
  }
  return path;
}

function make(name: string, attributes: Record<string, string | number>): SVGElement {
  const element = document.createElementNS('http://www.w3.org/2000/svg', name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, String(value));
  return element;
}

const stroke = (name: string, d: string, width: number) =>
  make('path', { class: name, d, 'stroke-width': width.toFixed(1) });

function red(cx: number, cy: number, r: number): Node {
  const all = document.createDocumentFragment();
  all.append(
    make('ellipse', { class: 'red', cx, cy, rx: r, ry: r * 0.96 }),
    make('ellipse', { class: 'dimple', cx, cy, rx: r * 0.48, ry: r * 0.46 }),
  );
  return all;
}

function white(cx: number, cy: number): Node {
  const all = make('g', { transform: `translate(${cx} ${cy})` });
  all.append(make('path', { class: 'white', d: WHITE_SHAPE }));
  for (const [x, y, r] of NUCLEUS)
    all.append(make('circle', { class: 'nucleus', cx: x, cy: y, r }));
  return all;
}

function number(x: number, y: number, count: number): Node {
  const text = make('text', { class: 'folded', x, y: y + 4 });
  text.textContent = `+${count}`;
  return text;
}
