import { flush } from 'solid-js';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../api/client';
import type { BoardData, Card, FilledColumn } from '../../api/shapes-board';
import { Board } from './model';
import { OFF, placeAt } from './moves';

const answers = vi.hoisted(() => ({
  change: vi.fn<(method: string, path: string, body?: unknown) => Promise<unknown>>(),
  forget: vi.fn<() => Promise<void>>(),
}));
vi.mock('../../api/page', () => ({ BASE: '/api/blood-source/v1', ...answers }));

const card = (number: number): Card =>
  ({
    number,
    kind: 'issue',
    title: `Task ${number}`,
    state: 'open',
    labels: [],
    assignees: [],
  }) as unknown as Card;
const column = (id: number, name: string, numbers: number[], done = false) =>
  ({
    id,
    name,
    color: '',
    done,
    limit: null,
    count: numbers.length,
    version: `${numbers}`,
    more: false,
    cards: numbers.map(card),
  }) as unknown as FilledColumn;
const page = (todo: number[], doing: number[], done: number[] = []) =>
  ({
    repo: { has: { issues: true, merge_requests: true, board: true, tracker: null } },
    columns: [column(1, 'To do', todo), column(2, 'Doing', doing), column(3, 'Done', done, true)],
    unplaced: 0,
    stored: true,
    editable: true,
  }) as unknown as BoardData;

/** The board on a server that answers with `page` whenever it is asked. */
function begin(first: BoardData) {
  const server = { page: first };
  const board = new Board(
    first,
    () => ({ data: server.page }),
    '/ada/engine',
    () => '/ada/engine/board',
    false,
  );
  answers.forget.mockImplementation(async () => board.take(server.page));
  const seen = () => {
    flush();
    return board.view().lists.map((list) => list.cards.map(({ number }) => number));
  };
  /** Moves a card to a place in a column. */
  const move = (number: number, to: number, at: number) => {
    const list = board.lists.find(({ id }) => id === to);
    if (list) board.move({ ...placeAt(list, at, number), card: card(number) });
  };
  return { board, server, seen, move };
}
/** A request that waits until the test answers it. */
function waiting() {
  let answer!: (value?: unknown) => void;
  let refuse!: (error: Error) => void;
  answers.change.mockImplementationOnce(
    () => new Promise((resolve, reject) => ((answer = resolve), (refuse = reject))),
  );
  return { answer: () => answer(), refuse: () => refuse(new ApiError('status', 'No.', 409)) };
}
const settle = () => new Promise((done) => setTimeout(done));

describe('the board on the screen', () => {
  beforeEach(() => void answers.change.mockResolvedValue(undefined));
  afterEach(() => void vi.resetAllMocks());

  it('shows a move at once and sends the neighbours', async () => {
    const { server, seen, move } = begin(page([1, 2], [3, 4]));
    const request = waiting();
    move(1, 2, 1);
    expect(seen()).toEqual([[2], [3, 1, 4], []]);
    expect(answers.change.mock.calls[0]?.slice(0, 3)).toEqual([
      'PUT',
      '/api/blood-source/v1/repos/ada/engine/board/cards/1',
      { column: 2, after: 3, before: 4 },
    ]);
    server.page = page([2], [3, 1, 4]);
    request.answer();
    await settle();
    expect(seen()).toEqual([[2], [3, 1, 4], []]);
  });

  it('goes back and says why when the server refuses, and keeps what others did', async () => {
    const { board, server, seen, move } = begin(page([1, 2], [3]));
    const request = waiting();
    move(1, 2, 0);
    server.page = page([2, 1, 5], [3]);
    request.refuse();
    await settle();
    expect(seen()).toEqual([[2, 1, 5], [3], []]);
    expect(board.view().wrong).toContain('#1');
    board.dismiss();
    flush();
    expect(board.view().wrong).toBe('');
  });

  it('takes back only the move that was refused', async () => {
    const { server, seen, move } = begin(page([1, 2], [3]));
    const first = waiting();
    move(1, 2, 0);
    move(2, 2, 0);
    expect(seen()).toEqual([[], [2, 1, 3], []]);
    server.page = page([1], [2, 3]);
    first.refuse();
    await settle();
    expect(answers.change).toHaveBeenCalledTimes(2);
    expect(seen()).toEqual([[1], [2, 3], []]);
  });

  it('keeps a move over answers that do not have it yet', () => {
    const { board, seen, move } = begin(page([1, 2], [3]));
    waiting();
    move(1, 2, 1);
    board.take(page([4, 1, 2], [3, 5]));
    expect(seen()).toEqual([[4, 2], [3, 1, 5], []]);
  });

  it('keeps the card in the hand when others move cards', () => {
    const { board, seen } = begin(page([1, 2], [3]));
    board.pickUp(1, 'keys');
    board.carry({ column: 2, after: 3, before: null });
    board.take(page([2, 1], [6, 3]));
    expect(seen()).toEqual([[2], [6, 3, 1], []]);
    board.letGo();
    expect(seen()).toEqual([[2, 1], [6, 3], []]);
    expect(answers.change).not.toHaveBeenCalled();
  });

  it('sends nothing for a card that is put down where it was', () => {
    const { board } = begin(page([1, 2], [3]));
    board.pickUp(1, 'pointer');
    board.carry({ column: 2, after: 3, before: null });
    board.carry({ column: 1, after: null, before: 2 });
    board.putDown();
    expect(answers.change).not.toHaveBeenCalled();
  });

  it('takes a card off the board', () => {
    const { board, seen } = begin(page([1, 2], [3]));
    waiting();
    board.move({ column: OFF, after: null, before: null, card: card(3) });
    expect(answers.change.mock.calls[0]?.[0]).toBe('DELETE');
    expect(seen()).toEqual([[1, 2], [], []]);
    expect(board.view().unplaced).toBe(1);
  });

  it('orders columns', async () => {
    const { board, server } = begin(page([1], [2]));
    board.shiftColumn(2, -1);
    flush();
    expect(board.view().lists.map(({ id }) => id)).toEqual([2, 1, 3]);
    expect(answers.change.mock.calls[0]?.slice(0, 3)).toEqual([
      'PUT',
      '/api/blood-source/v1/repos/ada/engine/board/columns',
      { order: [2, 1, 3] },
    ]);
    const { columns } = server.page;
    server.page = { ...server.page, columns: [columns[1]!, columns[0]!, columns[2]!] };
    await settle();
    flush();
    expect(board.view().lists.map(({ id }) => id)).toEqual([2, 1, 3]);
  });

  it('lets nobody pick up what they may not move', () => {
    const { board } = begin({ ...page([1], []), editable: false });
    expect(board.pickUp(1, 'keys')).toBe(false);
  });
});
