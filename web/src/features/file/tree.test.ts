import { expect, it } from 'vitest';
import { above, moveTo, PathTree, typedTo } from './tree';

const PATHS = ['.gitignore', 'a.txt', 'a/b/one', 'a/b/two', 'a/c', 'a0', 'src/x', 'zoo'];
const tree = new PathTree(PATHS);
const show = (open: string[]) =>
  tree.rows(new Set(open)).map((row) => `${'-'.repeat(row.level)}${row.name}`);

it('shows directories before files, and only what is open', () => {
  expect(show([])).toEqual(['-a', '-src', '-.gitignore', '-a.txt', '-a0', '-zoo']);
  expect(show(['a', 'a/b']).slice(0, 5)).toEqual(['-a', '--b', '---one', '---two', '--c']);
  // Open below something that is shut.
  expect(show(['a/b'])).toEqual(show([]));
});

it('counts neighbours, for those who hear the tree', () => {
  const row = tree.rows(new Set(['a'])).find((row) => row.path === 'a/c');
  expect(row).toMatchObject({ level: 2, place: 2, among: 2, at: 2 });
});

it('finds the end of large directories', () => {
  for (const count of [1, 2, 3, 31, 1000]) {
    const names = Array.from({ length: count }, (_, i) => `t/${String(i).padStart(4, '0')}`);
    const all = new PathTree(['a', ...names, 'z']).rows(new Set(['t']));
    expect(all).toHaveLength(count + 3);
    expect(all.at(-1)?.name).toBe('z');
  }
});

it('goes where the keys say', () => {
  const rows = tree.rows(new Set(['a']));
  expect(moveTo('ArrowRight', rows, 0)).toBe(1);
  expect(moveTo('ArrowLeft', rows, 2)).toBe(0);
  expect(moveTo('ArrowUp', rows, 0)).toBe(0);
  expect(moveTo('End', rows, 0)).toBe(rows.length - 1);
  expect(moveTo('x', rows, 0)).toBeUndefined();
});

it('finds names by their first letters, and goes round', () => {
  const rows = tree.rows(new Set());
  expect(rows[typedTo('a', rows, 0) ?? -1]?.name).toBe('a.txt');
  expect(rows[typedTo('a0', rows, 0) ?? -1]?.name).toBe('a0');
  expect(rows[typedTo('s', rows, 5) ?? -1]?.name).toBe('src');
  expect(typedTo('q', rows, 0)).toBeUndefined();
});

it('knows the directories above a path', () => {
  expect(above('a/b/c')).toEqual(['a', 'a/b']);
  expect(above('a')).toEqual([]);
});
