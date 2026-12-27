import { expect, it } from 'vitest';
import { linesOfHunk } from './hunk';

const HUNK = [
  '@@ -10,6 +10,7 @@ fn pump',
  ' a',
  ' b',
  ' c',
  ' d',
  '-old',
  '+new',
  '+more',
  ' e',
].join('\n');
const texts = (...of: Parameters<typeof linesOfHunk>) => linesOfHunk(...of).map((l) => l.text);

it('shows the lines of a comment and three before them', () => {
  expect(linesOfHunk(HUNK, 'new', 14, 14)).toEqual([
    { sign: ' ', old: 12, new: 12, text: 'c' },
    { sign: ' ', old: 13, new: 13, text: 'd' },
    { sign: '-', old: 14, new: 0, text: 'old' },
    { sign: '+', old: 0, new: 14, text: 'new' },
  ]);
  expect(texts(HUNK, 'old', 14, 14)).toEqual(['b', 'c', 'd', 'old']);
  expect(texts(HUNK, 'new', 10, 15)).toEqual(['a', 'b', 'c', 'd', 'old', 'new', 'more']);
});

it('gives what there is when the lines are not in the hunk', () => {
  // It began before the hunk, which was cut.
  expect(texts(HUNK, 'new', 2, 11)).toEqual(['a', 'b']);
  expect(texts(HUNK, 'new', 90, 91)).toEqual(['old', 'new', 'more', 'e']);
});

it('takes a hunk with one line, and nothing that is no hunk', () => {
  expect(texts('@@ -1 +1 @@\n-a\n+b\n\\ No newline at end of file', 'new', 1, 1)).toEqual([
    'a',
    'b',
  ]);
  expect(texts('', 'new', 1, 1)).toEqual([]);
  expect(texts('Binary files differ', 'new', 1, 1)).toEqual([]);
});
