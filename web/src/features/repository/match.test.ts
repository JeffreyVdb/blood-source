import { expect, it } from 'vitest';
import { findPaths, preparePaths } from './match';

const find = (paths: string[], text: string) =>
  findPaths(preparePaths(paths), text, 10).map((match) => match.path);

it('has the name of a file before its directories, and whole names before parts', () => {
  const paths = ['pump/other.ts', 'src/pumps.ts', 'src/pump.ts', 'src/a/pump', 'src/none.md'];
  expect(find(paths, 'pump')[0]).toBe('src/a/pump');
  expect(find(paths, 'pump').at(-1)).toBe('pump/other.ts');
  expect(find(paths, 'PUMP.TS')[0]).toBe('src/pump.ts');
});

it('finds letters that stand apart, at the starts of words first', () => {
  expect(find(['lib/xaxmx.ts', 'lib/AbcMen.ts'], 'am')[0]).toBe('lib/AbcMen.ts');
  const paths = ['web/src/app/xaccessx.ts', 'web/src/app/AccountMenu.tsx'];
  expect(find(paths, 'web acc')[0]).toBe('web/src/app/AccountMenu.tsx');
  expect(find(paths, 'xw')).toEqual([]);
});

it('needs each letter as often as it is typed', () => {
  expect(find(['a/b'], 'aab')).toEqual([]);
  expect(find(['aab'], 'aaab')).toEqual([]);
});

it('says which letters those were', () => {
  const [match] = findPaths(preparePaths(['src/pump.ts']), 'spts', 1);
  expect(match?.at.map((at) => match.path[at]).join('')).toBe('spts');
});

it('shows the beginning of the list while nothing is typed', () => {
  expect(find(['b', 'a'], ' ')).toEqual(['b', 'a']);
});
