import { expect, it } from 'vitest';
import type { FileChange } from '../../api/shapes-history';
import { putGutter, putLines } from './paint';
import { isImage, readPlace, writePlace } from './place';
import { cutAt, itemsOf, lineIn, lineInPair, notesAway, pairs, piecesOf, type Line } from './rows';

const side = (path: string) => ({ path, kind: 'file' as const, id: 'a'.repeat(40) });
const file = (more: Partial<FileChange>): FileChange => ({
  kind: 'modified',
  old: side('a'),
  new: side('a'),
  binary: false,
  additions: 1,
  deletions: 1,
  state: 'here',
  hunks: [],
  lines: 100,
  ...more,
});
const hunk = (old: number, now: number, signs: string) => ({
  old,
  new: now,
  section: 'fn x',
  signs,
  lines: [...signs].map((sign, at) => `${sign}${at}`),
  marks: [],
  words: [],
});

it('numbers the lines and says what is left out', () => {
  const items = itemsOf(file({ hunks: [hunk(10, 10, ' -+ '), hunk(50, 50, ' + ')] }), new Map());
  expect(items.map((item) => (item.kind === 'gap' ? item.gap : item.lines.length))).toEqual([
    { old: 1, new: 1, count: 9, section: 'fn x', above: false, below: true },
    4,
    { old: 13, new: 13, count: 37, section: 'fn x', above: true, below: true },
    3,
    { old: 52, new: 53, count: 48, section: '', above: true, below: false },
  ]);
  const [, lines] = items;
  expect(lines?.kind === 'lines' && lines.lines.map(({ old, new: now }) => [old, now])).toEqual([
    [10, 10],
    [11, 0],
    [0, 11],
    [12, 12],
  ]);
});

it('joins opened lines to the ones beside them until no gap is left', () => {
  const change = file({ hunks: [hunk(1, 1, '+ '), hunk(4, 5, ' -')], lines: 5 });
  const line = (at: number) => [at, { text: `line ${at}` }] as const;
  const kinds = (opened: number[]) =>
    itemsOf(change, new Map(opened.map(line))).map((item) =>
      item.kind === 'gap' ? `${item.gap.new}+${item.gap.count}` : item.lines.length,
    );
  expect(kinds([])).toEqual([2, '3+2', 2]);
  expect(kinds([3])).toEqual([3, '4+1', 2]);
  expect(kinds([4])).toEqual([2, '3+1', 3]);
  expect(kinds([3, 4])).toEqual([6]);
});

it('leaves nothing out of a new or deleted file, or one that became something else', () => {
  for (const change of [
    file({ kind: 'added', old: undefined, hunks: [hunk(0, 1, '++')], lines: 2 }),
    file({ kind: 'deleted', new: undefined, hunks: [hunk(1, 0, '--')], lines: 2 }),
    file({ kind: 'retyped', hunks: [hunk(1, 0, '-'), hunk(0, 1, '+')], lines: 1 }),
  ])
    expect(itemsOf(change, new Map()).map((item) => item.kind)).toEqual(['lines']);
});

it('puts deleted lines beside added ones', () => {
  const lines = [...' --+ +'].map((sign) => ({ sign, old: 1, new: 1, text: sign }) as Line);
  expect(pairs(lines).map(({ left, right }) => [left?.sign, right?.sign])).toEqual([
    [' ', ' '],
    ['-', '+'],
    ['-', undefined],
    [' ', ' '],
    [undefined, '+'],
  ]);
});

it('cuts a line by colours and changes and loses no text', () => {
  const text = 'let x = 10';
  expect(piecesOf(text, [0, 3, 1, 8, 2, 6], [4, 5])).toEqual([
    { text: 'let', kind: 1, isChanged: false },
    { text: ' ', kind: 0, isChanged: false },
    { text: 'x = ', kind: 0, isChanged: true },
    { text: '1', kind: 6, isChanged: true },
    { text: '0', kind: 6, isChanged: false },
  ]);
  for (const [marks, words] of [
    [
      [5, 100, 1],
      [0, 0],
    ],
    [
      [2, 2],
      [9, 9, 1],
    ],
    [
      [-3, 5, 1],
      [-1, 4],
    ],
    [
      [4, 2, 1, 1, 2, 2],
      [20, 3],
    ],
  ])
    expect(
      piecesOf(text, marks, words)
        .map((piece) => piece.text)
        .join(''),
    ).toBe(text);
});

it('writes lines as text, with their numbers and signs apart', () => {
  const lines: (Line | undefined)[] = [
    { sign: ' ', old: 9, new: 9, text: 'same' },
    { sign: '-', old: 10, new: 0, text: '<img src=x onerror=alert(1)>', words: [0, 4] },
    { sign: '+', old: 0, new: 10, text: '<script>', marks: [1, 6, 1], isUnended: true },
    undefined,
  ];
  const pre = document.createElement('pre');
  putLines(pre, lines, true);
  expect(pre.textContent).toBe('same\n<img src=x onerror=alert(1)>\n<script>\n\n');
  expect([...pre.children].map((child) => child.localName)).toEqual(['del', 'ins', 'span']);
  expect(pre.querySelectorAll('img, script')).toHaveLength(0);
  const gutter = document.createElement('div');
  putGutter(gutter, lines, 2, 'both');
  expect(gutter.textContent).toBe(' 9  9  \n10    -\n   10 +\n\n');
});

it('reads and writes places in a diff', () => {
  for (const place of [
    { path: 'src/a b#c:d.ts' },
    { path: 'شهادة/🧪', side: 'R', from: 3, to: 3 },
    { path: '100%', side: 'L', from: 10, to: 20 },
  ] as const) {
    const hash = writePlace(place);
    // As browsers give it back.
    expect(readPlace(new URL(hash, 'http://x/').hash)).toEqual(place);
  }
  for (const none of ['', '#', '#%E0%A4%A', '#a:b']) expect(readPlace(none), none).toBeUndefined();
});

it('knows images by their names, and never takes a pointer for one', () => {
  expect(isImage(side('a.PNG'))).toBe(true);
  expect(isImage({ ...side('a.png'), lfs: true })).toBe(false);
  expect(isImage({ ...side('a.png'), kind: 'link' })).toBe(false);
  expect(isImage(side('png'))).toBe(false);
});

it('cuts lines after each that has a note, and loses none', () => {
  const [item] = itemsOf(file({ hunks: [hunk(1, 1, ' -+ ')], lines: 3 }), new Map());
  const lines = item?.kind === 'lines' ? item.lines : [];
  expect(cutAt(lines, lineIn, [])).toEqual([{ rows: lines, notes: [] }]);
  const notes = [
    { side: 'R', line: 2 },
    { side: 'L', line: 2 },
    { side: 'R', line: 3 },
  ] as const;
  const signs = (rows: readonly Line[]) => rows.map(({ sign }) => sign).join('');
  expect(cutAt(lines, lineIn, notes).map(({ rows, notes }) => [signs(rows), notes])).toEqual([
    [' -', [notes[1]]],
    ['+', [notes[0]]],
    [' ', [notes[2]]],
  ]);
  // Beside each other, one row has both.
  expect(
    cutAt(pairs(lines), lineInPair, notes).map(({ rows, notes }) => [rows.length, notes]),
  ).toEqual([
    [2, [notes[0], notes[1]]],
    [1, [notes[2]]],
  ]);
});

it('knows the notes whose lines are left out', () => {
  const items = itemsOf(file({ hunks: [hunk(10, 10, ' + ')] }), new Map());
  const notes = [
    { side: 'R', line: 11 },
    { side: 'L', line: 11 },
    { side: 'R', line: 40 },
    { side: 'L', line: 2 },
  ] as const;
  expect(notesAway(items, notes)).toEqual([notes[2], notes[3]]);
  expect(notesAway([], notes)).toEqual(notes);
});
