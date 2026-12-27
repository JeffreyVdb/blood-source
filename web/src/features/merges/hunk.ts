import type { Side } from '../../api/shapes-merges';
import type { Line } from '../diff/rows';

/** So many lines before those that a comment is about. */
const BEFORE = 3;

/**
 * The lines of a hunk as Git writes it, up to the ones that a comment is about: these and a few
 * before them. Nothing if it is not a hunk.
 */
export function linesOfHunk(hunk: string, side: Side, first: number, last: number): Line[] {
  const [head = '', ...texts] = hunk.split('\n');
  const found = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(head);
  if (!found) return [];
  let [old, now] = [Number(found[1]), Number(found[2])];
  const lines: Line[] = [];
  for (const text of texts) {
    const sign = text[0];
    if (sign !== ' ' && sign !== '+' && sign !== '-') continue;
    lines.push({
      sign,
      old: sign === '+' ? 0 : old,
      new: sign === '-' ? 0 : now,
      text: text.slice(1),
    });
    if (sign !== '+') old += 1;
    if (sign !== '-') now += 1;
  }
  const at = (number: number) =>
    lines.findIndex((line) => (side === 'old' ? line.old : line.new) === number);
  const end = at(last);
  if (end < 0) return lines.slice(-BEFORE - 1);
  const start = at(first);
  return lines.slice(Math.max(0, (start < 0 ? end : start) - BEFORE), end + 1);
}
