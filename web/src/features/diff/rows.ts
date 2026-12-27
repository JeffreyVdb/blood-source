import type { FileChange } from '../../api/shapes-history';

/**
 * The lines of a changed file as they stand on the screen: what the server sent, the unchanged
 * lines that somebody opened in between, and the gaps that are left. It knows nothing of the page,
 * so that it can be tested alone.
 *
 * What a review puts between lines, such as comments, comes in by `cutAt`: notes.ts says how.
 */
export interface Line {
  sign: ' ' | '+' | '-';
  /** The numbers in the old and new file, 0 where it is not in one. */
  old: number;
  new: number;
  text: string;
  marks?: number[];
  /** Start and length of what changed inside the line. */
  words?: number[];
  isUnended?: boolean;
  isCut?: boolean;
}

/** Unchanged lines that are left out, by their numbers. */
export interface Gap {
  old: number;
  new: number;
  count: number;
  /** What the lines after it belong to, such as a function. */
  section: string;
  /** Whether there are lines on the screen above and below it. */
  above: boolean;
  below: boolean;
}

export type Item = { kind: 'gap'; gap: Gap } | { kind: 'lines'; lines: Line[] };

/** Lines that were opened, by their number in the new file. */
export type Opened = ReadonlyMap<number, { text: string; marks?: number[] }>;

export function itemsOf(file: FileChange, opened: Opened): Item[] {
  const items: Item[] = [];
  let lines: Line[] = [];
  const add = (line: Line) => {
    if (lines.length === 0) items.push({ kind: 'lines', lines });
    lines.push(line);
  };
  // The number after the last line so far, in both files.
  let [old, now] = [1, 1];
  const between = (until: number, section: string, isEnd: boolean) => {
    const apart = old - now;
    const context = (at: number) => {
      const line = opened.get(at);
      if (line) add({ sign: ' ', old: at + apart, new: at, ...line });
      return Boolean(line);
    };
    let from = now;
    while (from < until && context(from)) from += 1;
    if (from >= until) return;
    let to = until;
    while (opened.has(to - 1)) to -= 1;
    const above = items.length > 0;
    lines = [];
    const gap = { old: from + apart, new: from, count: to - from, section, above, below: !isEnd };
    items.push({ kind: 'gap', gap });
    for (let at = to; at < until; at += 1) context(at);
  };
  // Only of a file that is there before and after, and stays what it was, lines are left out.
  const hasGaps = Boolean(file.old && file.new) && file.kind !== 'retyped';
  for (const hunk of file.hunks) {
    if (hasGaps && hunk.new > now) between(hunk.new, hunk.section, false);
    [old, now] = [hunk.old || 1, hunk.new || 1];
    hunk.lines.forEach((text, at) => {
      const sign = (hunk.signs[at] ?? ' ') as Line['sign'];
      const line: Line = { sign, old: sign === '+' ? 0 : old, new: sign === '-' ? 0 : now, text };
      if (hunk.marks[at]?.length) line.marks = hunk.marks[at];
      if (hunk.words[at]?.length) line.words = hunk.words[at];
      if (hunk.unended?.includes(at)) line.isUnended = true;
      if (hunk.cut?.includes(at)) line.isCut = true;
      if (sign !== '+') old += 1;
      if (sign !== '-') now += 1;
      add(line);
    });
  }
  if (hasGaps && file.hunks.length > 0 && file.lines && file.lines >= now)
    between(file.lines + 1, '', true);
  return items;
}

/** A row of the view with two sides. Nothing where only the other side has a line. */
export interface Pair {
  left?: Line;
  right?: Line;
}

/** Puts what was deleted beside what was added in its place. */
export function pairs(lines: readonly Line[]): Pair[] {
  const all: Pair[] = [];
  for (let at = 0; at < lines.length;) {
    const line = lines[at];
    if (!line) break;
    if (line.sign === ' ') {
      all.push({ left: line, right: line });
      at += 1;
      continue;
    }
    const gone: Line[] = [];
    const come: Line[] = [];
    for (; lines[at]?.sign === '-'; at += 1) gone.push(lines[at] as Line);
    for (; lines[at]?.sign === '+'; at += 1) come.push(lines[at] as Line);
    for (let row = 0; row < Math.max(gone.length, come.length); row += 1)
      all.push({ left: gone[row], right: come[row] });
  }
  return all;
}

/** A line after which something stands: `L` counts in the old file, and `R` in the new one. */
export interface NotePlace {
  side: 'L' | 'R';
  line: number;
}

/** Rows that belong together, and what stands after the last of them. */
export interface Cut<T> {
  rows: T[];
  notes: NotePlace[];
}

/** Cuts rows after each line that has a note. `lineOf` says which line of a side a row shows, or 0. */
export function cutAt<T>(
  rows: readonly T[],
  lineOf: (row: T, side: NotePlace['side']) => number,
  notes: readonly NotePlace[],
): Cut<T>[] {
  if (notes.length === 0) return [{ rows: [...rows], notes: [] }];
  const cuts: Cut<T>[] = [];
  let now: Cut<T> = { rows: [], notes: [] };
  for (const row of rows) {
    now.rows.push(row);
    now.notes = notes.filter(({ side, line }) => lineOf(row, side) === line);
    if (now.notes.length === 0) continue;
    cuts.push(now);
    now = { rows: [], notes: [] };
  }
  if (now.rows.length > 0) cuts.push(now);
  return cuts;
}

/** The same place in the lines of one column, and beside each other. */
export const lineIn = (line: Line, side: NotePlace['side']) => (side === 'L' ? line.old : line.new);
export const lineInPair = ({ left, right }: Pair, side: NotePlace['side']) =>
  (side === 'L' ? left?.old : right?.new) ?? 0;

/** Those whose line is not on the screen: it is in a gap, or in a file that shows no lines. */
export const notesAway = (items: readonly Item[], notes: readonly NotePlace[]) =>
  notes.filter(
    ({ side, line }) =>
      !items.some(
        (item) => item.kind === 'lines' && item.lines.some((l) => lineIn(l, side) === line),
      ),
  );

/** So many lines are drawn together. */
export const BLOCK = 100;

export function blocks<T>(rows: readonly T[]): T[][] {
  const all: T[][] = [];
  for (let at = 0; at < rows.length; at += BLOCK) all.push(rows.slice(at, at + BLOCK));
  return all;
}

/** Pieces of a line that have the same colour, and are changed or not. */
export interface Piece {
  text: string;
  kind: number;
  isChanged: boolean;
}

/** Cuts a line where a colour or a changed word begins or ends. No text is lost, whatever they say. */
export function piecesOf(text: string, marks: number[] = [], words: number[] = []): Piece[] {
  const spans = (numbers: number[], width: 2 | 3) => {
    const found: { from: number; to: number; kind: number }[] = [];
    let done = 0;
    for (let at = 0; at + width <= numbers.length; at += width) {
      const [from = 0, length = 0, kind = 1] = numbers.slice(at, at + width);
      const to = Math.min(text.length, from + length);
      if (from < done || to <= from) continue;
      found.push({ from, to, kind });
      done = to;
    }
    return found;
  };
  const colours = spans(marks, 3);
  const changes = spans(words, 2);
  const cuts = [
    ...new Set([0, text.length, ...[...colours, ...changes].flatMap((s) => [s.from, s.to])]),
  ];
  cuts.sort((a, b) => a - b);
  const pieces: Piece[] = [];
  let [colour, change] = [0, 0];
  for (let at = 0; at + 1 < cuts.length; at += 1) {
    const [from = 0, to = 0] = [cuts[at], cuts[at + 1]];
    while ((colours[colour]?.to ?? Infinity) <= from) colour += 1;
    while ((changes[change]?.to ?? Infinity) <= from) change += 1;
    const isIn = (span?: { from: number }) => span !== undefined && span.from <= from;
    pieces.push({
      text: text.slice(from, to),
      kind: isIn(colours[colour]) ? (colours[colour]?.kind ?? 0) : 0,
      isChanged: isIn(changes[change]),
    });
  }
  return pieces;
}
