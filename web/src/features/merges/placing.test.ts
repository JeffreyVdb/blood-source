import { expect, it } from 'vitest';
import type { Merge, Talk, Talks } from '../../api/shapes-merges';
import { headAddress, headName, newMergeAddress } from './addresses';
import { isOpen, talksOf, waitingIn } from './here';
import { linesNamed, nameOfLines, placeOf, placesIn, talksAt, writingAt } from './placing';

const talk = (id: number, side: Talk['side'], now: Talk['now'], more: object = {}) =>
  ({ id, side, now, resolved: false, comments: [], ...more }) as unknown as Talk;
const lines = (path: string, side: 'L' | 'R', from: number, to: number) => ({
  path,
  side,
  from,
  to,
});

it('puts each conversation after its last line, and outdated ones nowhere', () => {
  const talks = [
    talk(1, 'new', { path: 'a', first: 3, last: 5 }),
    talk(2, 'new', { path: 'a', first: 5, last: 5 }),
    talk(3, 'old', { path: 'a', first: 5, last: 5 }),
    talk(4, 'new', { path: 'b', first: 1, last: 1 }),
    talk(5, 'new', null),
  ];
  expect(placeOf(talks[0]!)).toEqual({ path: 'a', side: 'R', line: 5 });
  expect(placeOf(talks[4]!)).toBeUndefined();
  const writing = [lines('a', 'R', 1, 2), lines('a', 'R', 4, 5), lines('b', 'L', 9, 9)];
  expect(placesIn('a', talks, writing)).toEqual([
    { side: 'R', line: 2 },
    { side: 'L', line: 5 },
    { side: 'R', line: 5 },
  ]);
  expect(talksAt('a', { side: 'R', line: 5 }, talks).map(({ id }) => id)).toEqual([1, 2]);
  expect(writingAt('a', { side: 'R', line: 5 }, writing)).toEqual([writing[1]]);
});

it('finds lines again by the name of their draft', () => {
  for (const one of [
    lines('src/pump.blood', 'R', 10, 12),
    lines('a b/ü#?:L3.txt', 'L', 7, 7),
    lines('a:R1', 'R', 1, 1),
  ])
    expect(linesNamed(nameOfLines(one))).toEqual(one);
  expect(linesNamed('')).toBeUndefined();
  expect(linesNamed('a.txt')).toBeUndefined();
});

it('counts what waits in a review, and what is still open', () => {
  const said = (pending: boolean, deleted: boolean, review = 1) => ({ pending, deleted, review });
  const talks = [
    talk(1, 'new', null, { comments: [said(false, false), said(true, false, 2)] }),
    talk(2, 'new', null, { comments: [said(true, true, 2)] }),
    talk(3, 'new', null, { comments: [said(true, false, 2)], resolved: true }),
  ];
  const all = { conversations: talks } as unknown as Talks;
  expect(waitingIn(all)).toBe(2);
  expect(talks.map(isOpen)).toEqual([true, false, false]);
  // An answer stays where the conversation began.
  expect(talksOf(all, 1).map(({ id }) => id)).toEqual([1]);
  expect(talksOf(all, 2).map(({ id }) => id)).toEqual([2, 3]);
});

it('names a branch with its repository only if that is another one', () => {
  const repo = { owner: 'ada', name: 'engine' };
  const head = (owner: string | null, repository: string | null, gone = false) =>
    ({
      owner,
      repository,
      branch: 'fix/a#b',
      gone,
      commit: '',
      paused: '',
    }) satisfies Merge['head'];
  expect(headName(repo, head('ada', 'engine'))).toBe('fix/a#b');
  expect(headName(repo, head('cleo', 'engine'))).toBe('cleo:fix/a#b');
  expect(headName(repo, head('cleo', 'motor'))).toBe('cleo/motor:fix/a#b');
  // Whose it is, is hidden.
  expect(headName(repo, head(null, null))).toBe('fix/a#b');
  expect(headAddress(head('cleo', 'motor'))).toBe('/cleo/motor/src/branch/fix/a%23b');
  expect(headAddress(head(null, null))).toBeUndefined();
  expect(headAddress(head('cleo', 'motor', true))).toBeUndefined();
  expect(newMergeAddress(repo)).toBe('/ada/engine/pulls/new');
  expect(newMergeAddress(repo, { base: 'main', head: 'cleo/motor:a&b' })).toBe(
    '/ada/engine/pulls/new?base=main&head=cleo%2Fmotor%3Aa%26b',
  );
});
