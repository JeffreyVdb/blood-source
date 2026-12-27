import { expect, it } from 'vitest';
import type { Line } from './rows';
import { step } from './walk';

const line = (sign: Line['sign'], old: number, now: number): Line => ({
  sign,
  old,
  new: now,
  text: '',
});
/** Two unchanged lines, one changed line, and one that is new. */
const LINES = [
  line(' ', 1, 1),
  line(' ', 2, 2),
  line('-', 3, 0),
  line('+', 0, 3),
  line('+', 0, 4),
  line(' ', 4, 5),
];

/** Goes through the lines with keys: `d` and `u` move, and `D` and `U` make the choice longer. */
function walk(keys: string, now?: { side: 'L' | 'R'; from: number; to: number }) {
  let end = now?.to;
  for (const key of keys) {
    const next = step(LINES, now, end, /d/i.test(key) ? 1 : -1, key === key.toUpperCase());
    if (next) [now, end] = [next.lines as typeof now, next.end];
  }
  return now && `${now.side}${now.from}-${now.to}`;
}

it('begins at the first change, and stops at both ends', () => {
  expect(walk('d')).toBe('L3-3');
  expect(walk('dd')).toBe('R3-3');
  expect(walk('ddu')).toBe('L3-3');
  expect(walk('dddddddd')).toBe('R5-5');
  expect(walk('duuuuu')).toBe('R1-1');
  expect(step([], undefined, undefined, 1, false)).toBeUndefined();
});

it('grows and shrinks from where it began, on one side', () => {
  expect(walk('ddD')).toBe('R3-4');
  expect(walk('ddDU')).toBe('R3-3');
  // Over the deleted line, which is not in the new file.
  expect(walk('ddU')).toBe('R2-3');
  expect(walk('ddUUD')).toBe('R2-3');
  // Over the new lines, which are not in the old one.
  expect(walk('dD')).toBe('L3-4');
});

it('goes on from lines that were chosen elsewhere', () => {
  expect(walk('d', { side: 'R', from: 2, to: 4 })).toBe('R5-5');
  // They are not on the screen.
  expect(walk('d', { side: 'R', from: 90, to: 91 })).toBe('R90-91');
});
