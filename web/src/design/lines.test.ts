import { expect, it } from 'vitest';
import { blocksOf, paintLine, readRange, widest, writeRange } from './lines';

it('reads and writes the lines in an address', () => {
  expect(readRange('#L10')).toEqual({ from: 10, to: 10 });
  expect(readRange('#L20-L10')).toEqual({ from: 10, to: 20 });
  expect(readRange('L10-20')).toEqual({ from: 10, to: 20 });
  for (const none of ['', '#L', '#L0', '#L1-', '#readme', '#L99999999999'])
    expect(readRange(none), none).toBeUndefined();
  expect(writeRange({ from: 3, to: 3 })).toBe('#L3');
  expect(writeRange({ from: 3, to: 9 })).toBe('#L3-L9');
});

const painted = (line: string, marks: number[]) => {
  const div = document.createElement('div');
  paintLine(div, line, marks);
  return div;
};

it('puts colours around text and never makes markup of it', () => {
  const div = painted('let <img src=x> = "ä😀"', [0, 3, 1, 18, 6, 5]);
  expect(div.textContent).toBe('let <img src=x> = "ä😀"');
  expect([...div.children].map((part) => [part.className, part.textContent])).toEqual([
    ['kw', 'let'],
    ['st', '"ä😀"'],
  ]);
});

it('loses no text, whatever the marks say', () => {
  for (const marks of [
    [5, 100, 1],
    [2, 2, 1, 1, 2, 2],
    [0, 0, 1],
    [0, 2, 99],
    [-3, 2, 1],
    [1, 2],
  ])
    expect(painted('abcdef', marks).textContent, String(marks)).toBe('abcdef');
});

it('knows how wide the widest line is', () => {
  expect(widest([])).toBe(0);
  expect(widest(['abc', '\ta', 'a\tb'])).toBe(5);
});

it('puts every line into one block', () => {
  const lines = Array.from({ length: 250 }, (_, at) => String(at));
  const blocks = blocksOf({ lines, marks: [] });
  expect(blocks.map((block) => block.first)).toEqual([1, 101, 201]);
  expect(blocks.flatMap((block) => block.lines)).toEqual(lines);
});
