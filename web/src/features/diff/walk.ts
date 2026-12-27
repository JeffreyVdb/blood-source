import type { Place } from './place';
import type { Item, Line } from './rows';

type Marked = Pick<Place, 'side' | 'from' | 'to'>;

/** The lines of a file on the screen, below each other, as the arrow keys go through them. */
export const linesOf = (items: readonly Item[]): Line[] =>
  items.flatMap((item) => (item.kind === 'lines' ? item.lines : []));

const sideOf = (line: Line): 'L' | 'R' => (line.sign === '-' ? 'L' : 'R');
const numberOn = (line: Line, side: 'L' | 'R') => (side === 'L' ? line.old : line.new);

/**
 * The next choice after an arrow key. `end` is the line where the last step ended: with Shift the
 * choice grows from its other end. Begins at the first line that changed.
 */
export function step(
  lines: readonly Line[],
  now: Marked | undefined,
  end: number | undefined,
  by: 1 | -1,
  grows: boolean,
): { lines: Marked; end: number; line: Line } | undefined {
  const from = now?.from ?? 0;
  const to = now?.to ?? from;
  const side = now?.side;
  if (!side || !from) {
    const first = lines.find(({ sign }) => sign !== ' ') ?? lines[0];
    if (!first) return undefined;
    const number = numberOn(first, sideOf(first));
    return { lines: { side: sideOf(first), from: number, to: number }, end: number, line: first };
  }
  const last = end === from || end === to ? end : by === 1 ? to : from;
  let at = lines.findIndex(
    (line) => numberOn(line, side) === last && (side === 'R' || line.sign !== '+'),
  );
  if (at < 0) return undefined;
  do at += by;
  while (grows && lines[at] && !numberOn(lines[at]!, side));
  const line = lines[at];
  if (!line) return undefined;
  if (!grows) {
    // An unchanged line is in both files. The choice stays on its side where it can.
    const next = side === 'L' && line.sign !== '+' && line.old ? 'L' : sideOf(line);
    const to = line.sign === ' ' ? 'R' : next;
    const number = numberOn(line, to);
    return { lines: { side: to, from: number, to: number }, end: number, line };
  }
  const start = last === from ? to : from;
  const number = numberOn(line, side);
  return {
    lines: { side, from: Math.min(start, number), to: Math.max(start, number) },
    end: number,
    line,
  };
}
