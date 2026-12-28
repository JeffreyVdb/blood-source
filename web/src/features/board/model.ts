import { createEffect, createSignal, flush, onCleanup, untrack } from 'solid-js';
import * as t from '#texts/board';
import { ApiError, askWhole, getJson, inWords, type Method } from '../../api/client';
import { BASE, change, forget, type PageState } from '../../api/page';
import type { BoardData, Card, FilledColumn } from '../../api/shapes-board';
import {
  apply,
  compose,
  inOrder,
  isSamePlace,
  OFF,
  positionOf,
  type List,
  type Loaded,
  type Move,
  type Place,
} from './moves';

/** What others did is asked for this often, as long as somebody can see the board. */
const LOOK_AGAIN_MS = 20_000;
/** Coming back to the window asks at once, but not each time it gets the focus. */
const JUST_ASKED_MS = 2_000;
const MORE_CARDS = 50;
/** The most that the server gives in one answer. */
const MOST_CARDS = 100;
const OFF_PAGE = 50;
const TYPING_MS = 150;

/** Which cards "Not on the board" shows. */
export type Kind = 'issues' | 'pulls';

/** The list "Not on the board". It has questions of its own, because it can be long, and searched. */
export interface Off {
  open: boolean;
  kind: Kind;
  words: string;
  cards: Card[];
  /** Of these words and this kind. */
  total: number;
  pages: number;
  /** Nothing has come yet for these words. */
  isWaiting: boolean;
  wrong: string;
}

/** A change that the screen shows already. It stays until an answer of the server has it, too. */
type Pending = ({ move: Move } | { order: number[] }) & {
  isDone: boolean;
  /** The columns have caught up, but the list of unplaced cards has yet to answer. */
  waitingForOff?: boolean;
};

/** A card in somebody's hand, or a column. */
export interface Held {
  move: Move;
  by: 'pointer' | 'keys';
  /** Where it was: the name of the list, for when it goes back. */
  from: string;
}

export interface View {
  /** From left to right. "Not on the board" is the first one while it is open. */
  lists: readonly List[];
  /** How many open issues have no card. */
  unplaced: number;
  off: Off;
  held?: Held;
  heldColumn?: number;
  /** Columns whose further cards are on their way, and those where that failed. */
  loading: ReadonlySet<number>;
  failed: ReadonlyMap<number, string>;
  /** Why the last change was taken back. */
  wrong: string;
}

/**
 * The board on the screen. The truth is what the server last said (`page`, `loaded` and `off`). What
 * somebody has just done lies above it as a list of moves, and is made again on every new answer. So
 * others' changes come in without undoing one's own, and a move that the server refuses goes
 * back by being taken out of that list.
 */
export class Board {
  private readonly loaded = new Map<number, Loaded>();
  private pending: Pending[] = [];
  private held?: Held;
  private heldOrder?: { id: number; order: number[] };
  private off: Off;
  private wrong = '';
  private readonly loading = new Map<number, Promise<void>>();
  private readonly failed = new Map<number, string>();
  /** What the columns were called before the first change gave them other numbers. */
  private readonly usual = new Map<number, FilledColumn>();
  private isSending = false;
  private asked = performance.now();
  private question = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private readonly set: (view: View) => void;
  readonly view: () => View;

  constructor(
    private page: BoardData,
    private readonly state: () => PageState<BoardData>,
    /** The address of the repository, and that of the page as it is in the browser. */
    private readonly home: string,
    private readonly address: () => string,
    isOffOpen: boolean,
  ) {
    const kind = page.repo.has.issues ? 'issues' : 'pulls';
    this.off = {
      open: isOffOpen,
      kind,
      words: '',
      cards: [],
      total: 0,
      pages: 1,
      isWaiting: true,
      wrong: '',
    };
    this.remember(page);
    const [view, set] = createSignal<View>(this.make());
    this.view = view;
    this.set = (next) => set(() => next);
    if (isOffOpen) void this.loadOff();
  }

  get isEditable() {
    return this.page.editable;
  }

  /** What is on the board now, also before the screen shows it. */
  get now(): View {
    return this.make();
  }

  get lists(): readonly List[] {
    return this.now.lists;
  }

  // What the server says

  /** A new answer for the page. */
  take(page: BoardData) {
    this.remember(page);
    this.page = page;
    const ids = new Set(page.columns.map(({ id }) => id));
    for (const id of this.loaded.keys()) if (!ids.has(id)) this.loaded.delete(id);
    this.publish();
    void this.loadStale();
  }

  private remember(page: BoardData) {
    if (!page.stored) for (const column of page.columns) this.usual.set(column.id, column);
  }

  /** The number that a column has now, if it was one of those that every board begins with. */
  private present = (id: number): number => {
    const usual = this.usual.get(id);
    if (!usual || this.page.columns.some((column) => column.id === id)) return id;
    const same = ({ name, done }: FilledColumn) => name === usual.name && done === usual.done;
    return this.page.columns.find(same)?.id ?? id;
  };

  private api = (rest: string) => `${BASE}/repos${this.home}/board${rest}`;

  /** Asks the server for everything that is on the screen, and lets go of changes that it has now. */
  async refresh(all = false): Promise<void> {
    this.asked = performance.now();
    const done = this.pending.filter(({ isDone }) => isDone);
    await forget(all ? this.home : this.address());
    // The answer reaches `take` through a signal.
    flush();
    if (this.state().error) return;
    await this.loadStale();
    if (this.off.open) {
      for (const one of done) one.waitingForOff = true;
      return this.loadOff();
    }
    if (done.length === 0) return;
    this.pending = this.pending.filter((one) => !done.includes(one));
    this.publish();
  }

  /** Looks for what others did, now and then, and when somebody comes back to the window. */
  watch(): () => void {
    const look = () => {
      if (document.visibilityState !== 'visible' || this.isSending) return;
      if (performance.now() - this.asked > JUST_ASKED_MS) void this.refresh();
    };
    const timer = setInterval(look, LOOK_AGAIN_MS);
    window.addEventListener('focus', look);
    document.addEventListener('visibilitychange', look);
    return () => {
      clearInterval(timer);
      clearTimeout(this.timer);
      window.removeEventListener('focus', look);
      document.removeEventListener('visibilitychange', look);
    };
  }

  // Cards further down

  private columnAt = (id: number) => this.page.columns.find((column) => column.id === id);

  /** Loads the next cards of a list. One question at a time for each. */
  loadMore(id: number, most = MORE_CARDS): Promise<void> {
    if (id === OFF) {
      this.off = { ...this.off, pages: this.off.pages + 1 };
      return this.loadOff();
    }
    const column = this.columnAt(id);
    if (!column) return Promise.resolve();
    return this.once(id, async () => {
      const list = compose(this.page.columns, this.loaded).find((one) => one.id === id);
      if (!list?.more) return;
      const { cards, more } = await this.askCards(id, list.cards.at(-1)?.number, most);
      this.loaded.set(id, { version: column.version, cards: [...list.cards, ...cards], more });
    });
  }

  /** Loads a column to its end: for a card that goes there. */
  async loadAll(id: number): Promise<void> {
    while (this.lists.find((list) => list.id === id)?.more && !this.failed.has(id)) {
      await this.loadMore(id, MOST_CARDS);
    }
  }

  /** Loads again what somebody had scrolled to, in each column where something happened. */
  private async loadStale(): Promise<void> {
    const stale = this.page.columns.filter((column) => {
      const rest = this.loaded.get(column.id);
      return rest && column.more && rest.version !== column.version;
    });
    await Promise.all(
      stale.map(({ id, version, cards: first }) =>
        this.once(id, async () => {
          const wanted = this.loaded.get(id)?.cards.length ?? 0;
          const cards = [...first];
          let more = true;
          while (more && cards.length < wanted) {
            const next = await this.askCards(id, cards.at(-1)?.number, MOST_CARDS);
            cards.push(...next.cards);
            more = next.more;
          }
          this.loaded.set(id, { version, cards, more });
        }),
      ),
    );
  }

  private askCards = (id: number, after: number | undefined, limit: number) =>
    getJson(this.api(`/columns/${id}/cards?limit=${limit}${after ? `&after=${after}` : ''}`), {
      read: (json) => json as { cards: Card[]; more: boolean },
    });

  private once(id: number, load: () => Promise<void>): Promise<void> {
    const now = this.loading.get(id);
    if (now) return now;
    this.failed.delete(id);
    const run = load()
      .catch(async (error: unknown) => {
        const isOld = error instanceof ApiError && error.code === 'outdated';
        if (!isOld) return void this.failed.set(id, inWords(error));
        // The last card has gone elsewhere meanwhile. The page says what is there now.
        this.loaded.delete(id);
        await this.refresh();
      })
      .finally(() => {
        this.loading.delete(id);
        this.publish();
      });
    this.loading.set(id, run);
    this.publish();
    return run;
  }

  // Not on the board

  showOff(open: boolean) {
    this.off = { ...this.off, open };
    this.publish();
    if (open) void this.loadOff();
  }

  lookFor(words: string, kind: Kind = this.off.kind) {
    if (words === this.off.words && kind === this.off.kind) return;
    const isOther = kind !== this.off.kind;
    this.off = { ...this.off, words, kind, pages: 1, isWaiting: true, wrong: '' };
    if (isOther) this.off = { ...this.off, cards: [], total: 0 };
    this.question += 1;
    this.publish();
    clearTimeout(this.timer);
    this.timer = setTimeout(() => void this.loadOff(), isOther ? 0 : TYPING_MS);
  }

  async loadOff(): Promise<void> {
    const question = (this.question += 1);
    const { kind, words, pages } = this.off;
    const query = new URLSearchParams({ type: kind, limit: `${OFF_PAGE}` });
    if (words.trim()) query.set('q', words.trim());
    try {
      const answers = await Promise.all(
        Array.from({ length: pages }, (_, at) =>
          askWhole(
            this.api(`/unplaced?${query}&page=${at + 1}`),
            {},
            {
              read: (json) => json as Card[],
            },
          ),
        ),
      );
      if (question !== this.question) return;
      const cards = new Map(answers.flatMap(({ value }) => value).map((c) => [c.number, c]));
      const total = Number(answers[0]?.response.headers.get('X-Total-Count') ?? cards.size);
      this.off = { ...this.off, cards: [...cards.values()], total, isWaiting: false, wrong: '' };
      this.pending = this.pending.filter((one) => !one.waitingForOff);
    } catch (error) {
      if (question !== this.question) return;
      this.off = { ...this.off, isWaiting: false, wrong: inWords(error) };
    }
    this.publish();
  }

  /** Whether a card belongs to what "Not on the board" shows now. */
  private isWanted = (card: Card) => {
    const words = this.off.words.trim().toLowerCase();
    return (
      card.kind === (this.off.kind === 'issues' ? 'issue' : 'merge') &&
      (card.title.toLowerCase().includes(words) || `${card.number}` === words.replace(/^[#!]/, ''))
    );
  };

  // What is on the screen

  private place(lists: readonly List[], move: Move): readonly List[] {
    return apply(lists, { ...move, column: this.present(move.column) }, this.isWanted);
  }

  /** What the server said with one's own changes, but without what is still in somebody's hand. */
  private settled(): readonly List[] {
    const { off } = this;
    const columns = compose(this.page.columns, this.loaded);
    // The columns and the unplaced cards arrive separately. A move can already be in the
    // columns while the old list still has the card. Give it one place before replaying moves.
    const placed = new Set<number>();
    if (off.open && off.cards.length) {
      for (const column of columns) for (const card of column.cards) placed.add(card.number);
    }
    const offList: List = {
      id: OFF,
      name: t.off,
      color: '',
      done: false,
      limit: null,
      count: this.page.unplaced,
      cards: off.open ? off.cards.filter((card) => !placed.has(card.number)) : [],
      more: off.cards.length < off.total,
    };
    let lists: readonly List[] = [offList, ...columns];
    for (const one of this.pending) {
      lists = 'move' in one ? this.place(lists, one.move) : this.sort(lists, one.order);
    }
    return lists;
  }

  private sort = (lists: readonly List[], order: number[]) =>
    inOrder(lists, [OFF, ...order.map(this.present)]);

  private make(): View {
    let lists = this.settled();
    if (this.held) lists = this.place(lists, this.held.move);
    if (this.heldOrder) lists = this.sort(lists, this.heldOrder.order);
    return {
      lists: this.off.open ? lists : lists.slice(1),
      unplaced: lists[0]?.count ?? 0,
      off: this.off,
      held: this.held,
      heldColumn: this.heldOrder?.id,
      loading: new Set(this.loading.keys()),
      failed: new Map(this.failed),
      wrong: this.wrong,
    };
  }

  private publish() {
    this.set(this.make());
  }

  // Moving cards

  /** Takes a card into the hand. Answers whether there is such a card. */
  pickUp(number: number, by: Held['by']): boolean {
    const now = positionOf(this.lists, number);
    if (!now || !this.isEditable) return false;
    const { list, at } = now;
    const card = list.cards[at] as Card;
    const after = list.cards[at - 1]?.number ?? null;
    const before = list.cards[at + 1]?.number ?? null;
    this.held = { move: { card, column: list.id, after, before }, by, from: list.name };
    this.publish();
    return true;
  }

  /** Moves the card in the hand, on this screen only. */
  carry(to: Place) {
    if (!this.held) return;
    const { move } = this.held;
    if (move.column === to.column && move.after === to.after && move.before === to.before) return;
    this.held = { ...this.held, move: { ...to, card: move.card } };
    this.publish();
  }

  /** Puts it down where it is. */
  putDown() {
    const { held } = this;
    this.held = undefined;
    if (held) this.move(held.move);
  }

  /** Takes it back to where it was. */
  letGo() {
    this.held = undefined;
    this.publish();
  }

  move(move: Move) {
    const now = this.settled();
    if (isSamePlace(now, this.place(now, move), move.card.number)) return this.publish();
    this.change({ move, isDone: false });
  }

  // Moving columns

  pickUpColumn(id: number) {
    const order = this.lists.filter((list) => list.id !== OFF).map((list) => list.id);
    this.heldOrder = { id, order };
    this.publish();
  }

  /** Puts the column in the hand at a place among the others. */
  carryColumn(at: number) {
    if (!this.heldOrder) return;
    const { id, order } = this.heldOrder;
    if (order.indexOf(id) === at) return;
    this.heldOrder = { id, order: order.filter((other) => other !== id).toSpliced(at, 0, id) };
    this.publish();
  }

  putDownColumn() {
    const { heldOrder } = this;
    this.heldOrder = undefined;
    const ids = this.settled()
      .map(({ id }) => id)
      .filter((id) => id !== OFF);
    if (!heldOrder || ids.join() === heldOrder.order.join()) return this.publish();
    this.change({ order: heldOrder.order, isDone: false });
  }

  letGoOfColumn() {
    this.heldOrder = undefined;
    this.publish();
  }

  /** Moves a column by one place. */
  shiftColumn(id: number, by: 1 | -1) {
    this.pickUpColumn(id);
    this.carryColumn((this.heldOrder?.order.indexOf(id) ?? 0) + by);
    this.putDownColumn();
  }

  // Sending

  dismiss() {
    this.wrong = '';
    this.publish();
  }

  /** Changes something else about the board, such as the name of a column, and shows it. */
  async edit(method: Method, rest: string, body?: object): Promise<void> {
    await change(method, this.api(rest), body, { forget: [] });
    await this.refresh(true);
  }

  private change(one: Pending) {
    this.pending = [...this.pending, one];
    this.wrong = '';
    this.publish();
    void this.send();
  }

  /** Sends one change after the other, in the order in which they were made. */
  private async send() {
    if (this.isSending) return;
    this.isSending = true;
    for (let one; (one = this.pending.find(({ isDone }) => !isDone));) {
      try {
        await this.sendOne(one);
        one.isDone = true;
      } catch (error) {
        this.pending = this.pending.filter((other) => other !== one);
        const reason = inWords(error);
        this.wrong =
          'move' in one
            ? t.notMoved({ number: `${one.move.card.number}`, reason })
            : t.notOrdered({ reason });
        this.publish();
      }
    }
    this.isSending = false;
    await this.refresh(true);
  }

  private sendOne(one: Pending): Promise<unknown> {
    if ('order' in one) {
      return change('PUT', this.api('/columns'), { order: one.order }, { forget: [] });
    }
    const { card, column, after, before } = one.move;
    const address = this.api(`/cards/${card.number}`);
    return column === OFF
      ? change('DELETE', address, undefined, { forget: [] })
      : change('PUT', address, { column, after, before }, { forget: [] });
  }
}

/** The board for as long as the page is there. */
export function createBoard(
  data: () => BoardData,
  state: () => PageState<BoardData>,
  places: { home: string; address: () => string; isOffOpen: boolean },
): Board {
  const board = new Board(untrack(data), state, places.home, places.address, places.isOffOpen);
  createEffect(data, (page) => board.take(page));
  onCleanup(board.watch());
  return board;
}
