import type { Card, FilledColumn } from '../../api/shapes-board';

/**
 * What a move does to the board, without a screen or a server. A move names neighbours, never a
 * position, and means the same here as on the server: behind `after` if that is in the column,
 * otherwise before `before` if that is, otherwise at the end. So a move can be made on whatever the
 * server last said, also when others have moved cards since.
 */

/** The list "Not on the board" is a list among the others. No column has this number. */
export const OFF = 0;

/** A column, or the list "Not on the board", with the cards that are known of it. */
export interface List {
  id: number;
  name: string;
  color: string;
  done: boolean;
  limit: number | null;
  count: number;
  cards: Card[];
  /** There are more cards behind these. */
  more: boolean;
}

export interface Place {
  column: number;
  after: number | null;
  before: number | null;
}

export interface Move extends Place {
  /** The card as it was, in case nobody knows any more where it is. */
  card: Card;
}

export interface Position {
  list: List;
  at: number;
}

export function positionOf(lists: readonly List[], number: number): Position | undefined {
  for (const list of lists) {
    const at = list.cards.findIndex((card) => card.number === number);
    if (at >= 0) return { list, at };
  }
  return undefined;
}

/** Whether putting a card there closes its issue. A merge request is never closed that way. */
export const closes = (card: Card, list: Pick<List, 'done'>) =>
  list.done && card.kind === 'issue' && card.state === 'open';

/** The place at which a card would be the one with this index, named by its neighbours. */
export function placeAt(list: List, index: number, number: number): Place {
  const others = list.cards.filter((card) => card.number !== number);
  const at = Math.max(0, Math.min(index, others.length));
  return {
    column: list.id,
    after: others[at - 1]?.number ?? null,
    before: others[at]?.number ?? null,
  };
}

/** The lists after a move. Those that it does not touch stay the same objects. */
export function apply(
  lists: readonly List[],
  move: Move,
  /** Whether "Not on the board" shows this card: it can be searched. */
  isWanted: (card: Card) => boolean = () => true,
): readonly List[] {
  const target = lists.find((list) => list.id === move.column);
  // Somebody has deleted the column. The server will say so.
  if (!target) return lists;
  const { number } = move.card;
  const from = positionOf(lists, number);
  const now = from?.list.cards[from.at] ?? move.card;
  const card: Card = closes(now, target) ? { ...now, state: 'closed', reason: 'done' } : now;
  return lists.map((list) => {
    const isFrom = list === from?.list;
    if (!isFrom && list !== target) return list;
    const cards = isFrom ? list.cards.filter((other) => other.number !== number) : [...list.cards];
    let count = list.count - (isFrom && isCounted(list, card) ? 1 : 0);
    if (list === target) {
      // One that no column has is off the board already, and counted.
      if (isCounted(list, card) && (from || list.id !== OFF)) count += 1;
      if (list.id !== OFF) cards.splice(indexFor(cards, move), 0, card);
      else if (card.state === 'open' && isWanted(card))
        cards.splice(byNumber(cards, number), 0, card);
    }
    return { ...list, cards, count };
  });
}

/** "Not on the board" counts open issues only. */
const isCounted = (list: List, card: Card) =>
  list.id !== OFF || (card.kind === 'issue' && card.state === 'open');

function indexFor(cards: readonly Card[], { after, before }: Place): number {
  const behind = cards.findIndex((card) => card.number === after);
  if (behind >= 0) return behind + 1;
  const ahead = cards.findIndex((card) => card.number === before);
  return ahead >= 0 ? ahead : cards.length;
}

/** That list has the newest first, wherever somebody lets go. */
function byNumber(cards: readonly Card[], number: number): number {
  const at = cards.findIndex((card) => card.number < number);
  return at < 0 ? cards.length : at;
}

/** Whether a card is in the same column between the same cards. */
export function isSamePlace(a: readonly List[], b: readonly List[], number: number): boolean {
  const [one, other] = [positionOf(a, number), positionOf(b, number)];
  if (!one || !other || one.list.id !== other.list.id) return false;
  const near = ({ list, at }: Position) => [list.cards[at - 1]?.number, list.cards[at + 1]?.number];
  return one.list.id === OFF || near(one).join() === near(other).join();
}

export type Step = 'up' | 'down' | 'back' | 'on' | 'first' | 'last';

/** Where a card goes with a key: one place, one column, or to an end. Nothing if there is no way. */
export function step(lists: readonly List[], number: number, way: Step): Place | undefined {
  const now = positionOf(lists, number);
  if (!now) return undefined;
  const { list, at } = now;
  if (way === 'back' || way === 'on') {
    const next = lists[lists.indexOf(list) + (way === 'on' ? 1 : -1)];
    return next && placeAt(next, at, number);
  }
  const last = list.cards.length - 1;
  const to = { up: at - 1, down: at + 1, first: 0, last }[way];
  if (list.id === OFF || to === at || to < 0 || to > last) return undefined;
  return placeAt(list, to, number);
}

/** Cards behind the first ones of a column, which somebody has loaded by scrolling. */
export interface Loaded {
  /** The version of the column that they belong to. */
  version: string;
  /** All cards from the first on. */
  cards: Card[];
  more: boolean;
}

/**
 * The columns as the server last said, with what was loaded beyond their first cards. If a column has
 * another version since, the first cards are right and the rest is what is still known, until it
 * is loaded again. No card is in two columns.
 */
export function compose(
  columns: readonly FilledColumn[],
  loaded: ReadonlyMap<number, Loaded>,
): List[] {
  const isFresh = (column: FilledColumn) => loaded.get(column.id)?.version === column.version;
  const sure = new Set<number>();
  for (const column of columns) {
    const cards = isFresh(column) ? (loaded.get(column.id)?.cards ?? []) : column.cards;
    for (const card of [...column.cards, ...cards]) sure.add(card.number);
  }
  return columns.map((column) => {
    const { id, name, color, done, limit, count } = column;
    const rest = loaded.get(id);
    const list = { id, name, color, done, limit, count };
    // Everything fits into the first cards again.
    if (!rest || !column.more) return { ...list, cards: column.cards, more: column.more };
    const first = new Set(column.cards.map((card) => card.number));
    const behind = rest.cards.filter(
      ({ number }) => !first.has(number) && (isFresh(column) || !sure.has(number)),
    );
    return { ...list, cards: [...column.cards, ...behind], more: rest.more };
  });
}

/** The columns in an order that names some of them. Others keep to the end. */
export function inOrder<T extends { id: number }>(lists: readonly T[], order: readonly number[]) {
  const rank = ({ id }: T) => (order.includes(id) ? order.indexOf(id) : order.length);
  return [...lists].sort((a, b) => rank(a) - rank(b));
}
