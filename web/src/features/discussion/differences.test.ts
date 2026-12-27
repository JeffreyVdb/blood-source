import { expect, it } from 'vitest';
import { differences, shortened } from './differences';

const SIGNS = { same: ' ', added: '+', removed: '-' };
const show = (before: string, after: string) =>
  differences(before, after).map(({ kind, text }) => SIGNS[kind] + text);

it('says which lines are new and which are gone', () => {
  expect(show('a\nb\nc', 'a\nx\nc')).toEqual([' a', '-b', '+x', ' c']);
  expect(show('a\nb\nc\nd', 'b\nc\nx\nd')).toEqual(['-a', ' b', ' c', '+x', ' d']);
  expect(show('', 'a\nb')).toEqual(['+a', '+b']);
  expect(show('a', '')).toEqual(['-a']);
  expect(show('a\r\nb', 'a\nb')).toEqual([' a', ' b']);
});

it('gives both texts back', () => {
  const before = 'q\na\nb\nq\nc\nd\nq';
  const after = 'a\nq\nb\nd\nc\nq\nq';
  const lines = differences(before, after);
  const of = (not: string) =>
    lines
      .filter((l) => l.kind !== not)
      .map((l) => l.text)
      .join('\n');
  expect(of('added')).toBe(before);
  expect(of('removed')).toBe(after);
});

it('takes no longer than a moment for the longest texts', () => {
  const long = (word: string) => Array.from({ length: 30_000 }, (_, n) => `${word}${n}`).join('\n');
  const start = performance.now();
  expect(differences(long('a'), long('b'))).toHaveLength(60_000);
  expect(performance.now() - start).toBeLessThan(1000);
});

it('leaves out what is far from a change, but never a single line', () => {
  const lines = (n: number) => Array.from({ length: n }, (_, i) => `l${i}`);
  const before = lines(20).join('\n');
  const after = [...lines(10), 'new', ...lines(20).slice(10)].join('\n');
  const short = shortened(differences(before, after));
  expect(short[0]).toBe(7);
  expect(short.at(-1)).toBe(7);
  expect(short).toHaveLength(9);
  const near = shortened(differences(lines(5).join('\n'), [...lines(4), 'x'].join('\n')));
  expect(near[0]).toEqual({ kind: 'same', text: 'l0' });
});
