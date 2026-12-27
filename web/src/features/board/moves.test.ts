import { describe, expect, it } from 'vitest';
import type { Card, FilledColumn } from '../../api/shapes-board';
import {
  apply,
  compose,
  inOrder,
  isSamePlace,
  OFF,
  placeAt,
  positionOf,
  step,
  type List,
  type Move,
} from './moves';

const card = (number: number, more: Partial<Card> = {}): Card => ({
  number,
  title: `Card ${number}`,
  kind: 'issue',
  state: 'open',
  reason: null,
  draft: false,
  comments: 0,
  labels: [],
  assignees: [],
  milestone: null,
  due: null,
  updated: '2026-01-01T00:00:00Z',
  ...more,
});
const list = (id: number, numbers: number[], more: Partial<List> = {}): List => ({
  id,
  name: `List ${id}`,
  color: '',
  done: false,
  limit: null,
  count: numbers.length,
  cards: numbers.map((n) => card(n)),
  more: false,
  ...more,
});
const move = (number: number, column: number, after?: number, before?: number): Move => ({
  card: card(number),
  column,
  after: after ?? null,
  before: before ?? null,
});
const numbers = (lists: readonly List[]) =>
  Object.fromEntries(lists.map(({ id, cards }) => [id, cards.map((c) => c.number)]));

/** What docs/ISSUES-AND-MERGE-REQUESTS.md says a move does, written a second time. */
function said(lists: Record<number, number[]>, { card: { number }, column, after, before }: Move) {
  const next = Object.fromEntries(
    Object.entries(lists).map(([id, all]) => [id, all.filter((n) => n !== number)]),
  );
  const to = next[column] ?? [];
  if (after !== null && to.includes(after)) to.splice(to.indexOf(after) + 1, 0, number);
  else if (before !== null && to.includes(before)) to.splice(to.indexOf(before), 0, number);
  else to.push(number);
  return next;
}

describe('a move', () => {
  const lists = [list(1, [1, 2, 3]), list(2, [4, 5])];

  it('goes behind one neighbour, else before the other, else to the end', () => {
    expect(numbers(apply(lists, move(1, 2, 4, 5)))).toEqual({ 1: [2, 3], 2: [4, 1, 5] });
    expect(numbers(apply(lists, move(1, 2, 99, 4)))).toEqual({ 1: [2, 3], 2: [1, 4, 5] });
    expect(numbers(apply(lists, move(1, 2, 99, 98)))).toEqual({ 1: [2, 3], 2: [4, 5, 1] });
    expect(numbers(apply(lists, move(3, 1, undefined, 1)))).toEqual({ 1: [3, 1, 2], 2: [4, 5] });
  });

  it('counts, and leaves other lists as they are', () => {
    const three = [...lists, list(3, [6], { count: 40, more: true })];
    const after = apply(three, move(1, 2, 4));
    expect(after.map(({ count }) => count)).toEqual([2, 3, 40]);
    expect(after[2]).toBe(three[2]);
  });

  it('closes an issue in the column for what is done, and no merge request', () => {
    const done = [list(1, [1]), list(2, [], { done: true })];
    expect(apply(done, move(1, 2))[1]?.cards[0]).toMatchObject({ state: 'closed', reason: 'done' });
    const merge = [{ ...list(1, []), cards: [card(1, { kind: 'merge' })] }, done[1] as List];
    expect(apply(merge, move(1, 2))[1]?.cards[0]?.state).toBe('open');
  });

  it('changes nothing when the column is gone, and brings a card that nobody knows', () => {
    expect(apply(lists, move(1, 77))).toBe(lists);
    expect(numbers(apply(lists, move(50, 2, 4)))).toEqual({ 1: [1, 2, 3], 2: [4, 50, 5] });
  });

  it('sorts by number off the board, and counts only open issues there', () => {
    const off = [list(OFF, [9, 7, 3], { count: 12 }), list(1, [8, 2])];
    const after = apply(off, move(8, OFF, undefined, undefined));
    expect(numbers(after)).toEqual({ [OFF]: [9, 8, 7, 3], 1: [2] });
    expect(after[0]?.count).toBe(13);
    const closed = [off[0] as List, { ...list(1, []), cards: [card(8, { state: 'closed' })] }];
    expect(apply(closed, move(8, OFF))[0]).toMatchObject({ count: 12, cards: { length: 3 } });
    expect(numbers(apply(off, move(8, OFF), () => false))).toEqual({ [OFF]: [9, 7, 3], 1: [2] });
    expect(apply(off, move(7, 1, 8))[0]?.count).toBe(11);
  });

  it('does what the server does, for any moves and any changes by others', () => {
    let seed = 7;
    const random = (below: number) => {
      seed = (seed * 48271) % 2147483647;
      return seed % below;
    };
    for (let round = 0; round < 300; round += 1) {
      let ours: readonly List[] = [list(1, [1, 2, 3, 4]), list(2, [5, 6]), list(3, [])];
      let theirs: Record<number, number[]> = numbers(ours);
      for (let n = 0; n < 12; n += 1) {
        const one = random(7) + 1;
        if (!positionOf(ours, one)) continue;
        const next = move(one, random(3) + 1, random(8), random(8));
        if (next.after === one) next.after = null;
        if (next.before === one) next.before = null;
        ours = apply(ours, next);
        theirs = said(theirs, next);
        expect(numbers(ours)).toEqual(theirs);
      }
    }
  });
});

describe('two people at once', () => {
  it('keeps a move between its neighbours when others have moved cards', () => {
    const mine = move(1, 2, 4, 5);
    // Meanwhile somebody put 6 on top and took 4 away.
    expect(numbers(apply([list(1, [1, 2, 3, 4]), list(2, [6, 5])], mine))).toEqual({
      1: [2, 3, 4],
      2: [6, 1, 5],
    });
  });

  it('goes back by leaving the move out', () => {
    const lists = [list(1, [1, 2, 3]), list(2, [4])];
    const [first, second] = [move(1, 2, 4), move(2, 2, 1)];
    expect(
      numbers([first, second].reduce<readonly List[]>((all, m) => apply(all, m), lists)),
    ).toEqual({
      1: [3],
      2: [4, 1, 2],
    });
    // The first was refused. The second still has a place.
    expect(numbers(apply(lists, second))).toEqual({ 1: [1, 3], 2: [4, 2] });
  });
});

describe('a place', () => {
  it('is named by neighbours, never by the card itself', () => {
    const one = list(1, [1, 2, 3]);
    expect(placeAt(one, 0, 2)).toEqual({ column: 1, after: null, before: 1 });
    expect(placeAt(one, 1, 2)).toEqual({ column: 1, after: 1, before: 3 });
    expect(placeAt(one, 9, 2)).toEqual({ column: 1, after: 3, before: null });
    expect(placeAt(list(2, []), 4, 2)).toEqual({ column: 2, after: null, before: null });
  });

  it('is the same when a card comes back to it', () => {
    const lists = [list(1, [1, 2, 3]), list(2, [4])];
    expect(isSamePlace(lists, apply(lists, move(2, 1, 1, 3)), 2)).toBe(true);
    expect(isSamePlace(lists, apply(lists, move(2, 1, 3)), 2)).toBe(false);
    expect(isSamePlace(lists, apply(lists, move(2, 2, 4)), 2)).toBe(false);
  });
});

describe('keys', () => {
  const lists = [list(OFF, [9]), list(1, [1, 2, 3]), list(2, [4]), list(3, [])];
  const after = (number: number, way: Parameters<typeof step>[2]) => {
    const to = step(lists, number, way);
    return to && numbers(apply(lists, { ...to, card: card(number) }));
  };

  it('move one place, one column, or to an end', () => {
    expect(after(2, 'up')?.[1]).toEqual([2, 1, 3]);
    expect(after(2, 'down')?.[1]).toEqual([1, 3, 2]);
    expect(after(3, 'first')?.[1]).toEqual([3, 1, 2]);
    expect(after(1, 'last')?.[1]).toEqual([2, 3, 1]);
    expect(after(3, 'on')).toMatchObject({ 1: [1, 2], 2: [4, 3] });
    expect(after(4, 'on')).toMatchObject({ 2: [], 3: [4] });
    expect(after(1, 'back')).toMatchObject({ [OFF]: [9, 1], 1: [2, 3] });
  });

  it('do nothing where there is no way on', () => {
    expect(after(1, 'up')).toBeUndefined();
    expect(after(3, 'down')).toBeUndefined();
    expect(after(9, 'back')).toBeUndefined();
    expect(after(9, 'down')).toBeUndefined();
    expect(step(lists, 77, 'up')).toBeUndefined();
  });
});

describe('what was loaded by scrolling', () => {
  const column = (id: number, cards: number[], more: boolean, version = 'a'): FilledColumn => ({
    ...list(id, cards),
    more,
    version,
  });
  const loaded = (cards: number[], version = 'a', more = false) => ({
    cards: cards.map((n) => card(n)),
    version,
    more,
  });

  it('stays while the column is the same', () => {
    const all = compose([column(1, [1, 2], true)], new Map([[1, loaded([1, 2, 3, 4], 'a', true)]]));
    expect(numbers(all)).toEqual({ 1: [1, 2, 3, 4] });
    expect(all[0]?.more).toBe(true);
  });

  it('never shows a card twice when it went elsewhere', () => {
    const all = compose(
      [column(1, [1, 2], true, 'b'), column(2, [4, 5], false, 'b')],
      new Map([[1, loaded([1, 2, 3, 4])]]),
    );
    expect(numbers(all)).toEqual({ 1: [1, 2, 3], 2: [4, 5] });
    // It went behind the first cards of another column, whose rest is loaded again already.
    const both = compose(
      [column(1, [1, 2], true, 'b'), column(2, [5, 6], true, 'b')],
      new Map([
        [1, loaded([1, 2, 3, 4])],
        [2, loaded([5, 6, 4], 'b')],
      ]),
    );
    expect(numbers(both)).toEqual({ 1: [1, 2, 3], 2: [5, 6, 4] });
  });

  it('is left out when everything fits into the first cards', () => {
    const all = compose([column(1, [1], false, 'b')], new Map([[1, loaded([1, 2, 3])]]));
    expect(numbers(all)).toEqual({ 1: [1] });
  });
});

it('puts columns in an order, and new ones at the end', () => {
  expect(inOrder([{ id: 1 }, { id: 2 }, { id: 3 }], [3, 1]).map(({ id }) => id)).toEqual([3, 1, 2]);
});
