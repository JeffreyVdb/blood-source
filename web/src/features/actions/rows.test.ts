import { describe, expect, it } from 'vitest';
import { groupsOf, rowsOf, type Mark } from './rows';

const mark = (number: number, isEnd = false): Mark => ({ number, step: 1, isEnd });

describe('groups', () => {
  it('end where they say, at the next one, or at the end of the step', () => {
    const marks = [mark(1), mark(4, true), mark(6), mark(8), mark(30)];
    expect(groupsOf(marks, { from: 0, to: 12 })).toEqual([
      { head: 1, end: 5, closed: true },
      { head: 6, end: 8, closed: false },
      { head: 8, end: 12, closed: false },
    ]);
  });
  it('fold nothing of which nobody knows whether it is theirs', () => {
    const marks = [mark(1), mark(6)];
    const known = [{ head: 1, end: 6, closed: false }];
    expect(groupsOf(marks, { from: 0, to: 12 }, 8)).toEqual(known);
    // Of a step that ends before that, all is known.
    expect(groupsOf(marks, { from: 0, to: 8 }, 8)).toEqual([
      ...known,
      { head: 6, end: 8, closed: false },
    ]);
  });
  it('need no beginning', () => {
    expect(groupsOf([mark(3, true)], { from: 0, to: 5 })).toEqual([]);
  });
});

describe('rows', () => {
  const lines = { from: 10, to: 30 };
  const groups = groupsOf([mark(12), mark(15, true), mark(20)], lines);

  it('leave out what is folded, and find each line again', () => {
    const rows = rowsOf(lines, groups, () => false);
    expect(rows.length).toBe(20 - 3 - 9);
    const shown = Array.from({ length: rows.length }, (_, row) => rows.lineAt(row));
    expect(shown).toEqual([10, 11, 12, 16, 17, 18, 19, 20]);
    expect(shown.map((line) => rows.rowOf(line))).toEqual([0, 1, 2, 3, 4, 5, 6, 7]);
    for (const line of [9, 13, 15, 21, 29, 30]) expect(rows.rowOf(line)).toBeUndefined();
  });
  it('show an open group without the line that ends it', () => {
    const rows = rowsOf(lines, groups, () => true);
    expect(rows.length).toBe(19);
    expect(rows.rowOf(15)).toBeUndefined();
    expect(rows.lineAt(5)).toBe(16);
  });
  it('can be a hundred thousand', () => {
    const rows = rowsOf({ from: 0, to: 100_000 }, [], () => true);
    expect(rows.lineAt(99_999)).toBe(99_999);
    expect(rowsOf({ from: 5, to: 5 }, [], () => true).length).toBe(0);
  });
});
