import { flush } from 'solid-js';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../api/client';
import { Log, MOST_LOOKS, MOST_MARKS, type Answer, type Ask, type LogLine } from './log';
import { groupsOf } from './rows';

const line = (number: number, text = `line ${number}`): LogLine => ({
  number,
  time: 0,
  step: 1,
  text,
});
const lines = (from: number, to: number) =>
  Array.from({ length: Math.max(0, to - from) }, (_, at) => line(from + at));
const answer = (more: Partial<Answer>): Answer => ({
  lines: [],
  next: 0,
  is_complete: false,
  again_ms: 0,
  ...more,
});
const lost = () => new ApiError('unreachable', 'No answer');

let log: Log | undefined;
afterEach(() => log?.stop());

/** A log whose sleeps are over at once, and are written down. */
function make(ask: Ask, total: number, hidden = () => false) {
  const slept: number[] = [];
  const sleep = (ms: number) => {
    slept.push(ms);
    return Promise.resolve();
  };
  log = new Log(ask, total, { hidden, sleep });
  return { log, slept };
}

describe('a long log', () => {
  it('loads only what somebody looks at, and each piece once', async () => {
    const ask = vi.fn<Ask>(({ from, limit }) =>
      Promise.resolve(answer({ lines: lines(Number(from), Number(from) + Number(limit)) })),
    );
    const { log } = make(ask, 100_000);
    log.need({ from: 70_490, to: 70_510 });
    log.need({ from: 70_490, to: 70_510 });
    await vi.waitFor(() => expect(log.line(70_505)?.text).toBe('line 70505'));
    expect(ask.mock.calls.map(([query]) => query)).toEqual([
      { from: 70_000, limit: 500 },
      { from: 70_500, limit: 500 },
    ]);
    log.need({ from: 70_495, to: 70_505 });
    expect(ask).toHaveBeenCalledTimes(2);
    expect(log.line(0)).toBeUndefined();
  });

  it('goes on until everything is there when an answer has less than was asked for', async () => {
    // Long lines: only 16 of them fit into one answer.
    const ask = vi.fn<Ask>(({ from }) =>
      Promise.resolve(
        answer({ lines: lines(Number(from), Number(from) + 16), next: Number(from) + 16 }),
      ),
    );
    const { log } = make(ask, 500);
    log.need({ from: 0, to: 40 });
    // Somebody scrolls on before the first answer is there.
    log.need({ from: 100, to: 120 });
    await vi.waitFor(() => expect(log.line(119)).toBeDefined());
    for (let number = 0; number < 120; number += 1) expect(log.line(number)?.number).toBe(number);
    expect(ask).toHaveBeenCalledTimes(8);
    log.need({ from: 0, to: 120 });
    expect(ask).toHaveBeenCalledTimes(8);
  });

  it('says which lines are damaged, and asks for them once', async () => {
    const there = [...lines(0, 4), ...lines(5, 8), ...lines(10, 12)];
    const ask = vi.fn<Ask>(({ from }) =>
      Promise.resolve(
        answer({ lines: there.filter((one) => one.number >= Number(from)), next: 14 }),
      ),
    );
    const { log } = make(ask, 20);
    log.need({ from: 0, to: 20 });
    await vi.waitFor(() => expect(log.damageAt(19)).toBeDefined());
    expect([4, 8, 9, 12, 19].map((number) => log.damageAt(number))).toEqual([
      { from: 4, to: 5 },
      { from: 8, to: 10 },
      { from: 8, to: 10 },
      { from: 12, to: 20 },
      { from: 12, to: 20 },
    ]);
    expect(log.damageAt(5)).toBeUndefined();
    // The second question got no further, so there is no third.
    expect(ask.mock.calls.map(([{ from }]) => from)).toEqual([0, 14]);
    log.need({ from: 0, to: 20 });
    expect(ask).toHaveBeenCalledTimes(2);
  });

  it('does not keep everything', async () => {
    const ask: Ask = ({ from }) =>
      Promise.resolve(answer({ lines: lines(Number(from), Number(from) + 500) }));
    const { log } = make(ask, 100_000);
    for (let from = 0; from < 100_000; from += 500) log.need({ from, to: from + 1 });
    await vi.waitFor(() => expect(log.line(99_999)).toBeDefined());
    expect(log.line(0)).toBeUndefined();
  });

  it('is searched in several requests', async () => {
    const ask = vi.fn<Ask>(({ from }) =>
      Promise.resolve(
        from === 0
          ? answer({ lines: [line(3)], next: 50_000 })
          : answer({ lines: [line(60_000)], next: 80_000, is_complete: true }),
      ),
    );
    const { log } = make(ask, 80_000);
    const { signal } = new AbortController();
    expect(await log.search('x', 10, signal)).toEqual({ found: [3, 60_000], more: false });
    expect(await log.search('x', 1, signal)).toEqual({ found: [3], more: true });
  });

  it('finds its groups, and not what only looks like one', async () => {
    const found = [line(2, '##[group]A'), line(3, 'a group] b'), line(5, '##[endgroup]')];
    const { log } = make(() => Promise.resolve(answer({ lines: found, is_complete: true })), 9);
    await log.findGroups();
    flush();
    expect(log.marks().map(({ number, isEnd }) => [number, isEnd])).toEqual([
      [2, false],
      [5, true],
    ]);
  });
});

describe('the groups of a log', () => {
  /** A server that searches as the real one does: so many lines in one answer, and exact words. */
  const searching = (text: (number: number) => string, total: number, atOnce = 1000) =>
    vi.fn<Ask>(({ from, q }) => {
      const found: LogLine[] = [];
      let number = Number(from);
      for (; number < total && found.length < atOnce; number += 1)
        if (text(number).includes(String(q))) found.push(line(number, text(number)));
      return Promise.resolve(answer({ lines: found, next: number, is_complete: number >= total }));
    });

  it('are looked for by their exact marks', async () => {
    const texts = ['##[group]A', 'a group] b', '##[GROUP]', '##[endgroup]', 'x ##[group]'];
    const ask = searching((number) => texts[number]!, texts.length);
    const { log } = make(ask, texts.length);
    await log.findGroups();
    flush();
    expect(ask.mock.calls.map(([query]) => query)).toEqual([
      { from: 0, q: '##[group]' },
      { from: 0, q: '##[endgroup]' },
    ]);
    expect(log.marks().map(({ number }) => number)).toEqual([0, 3]);
    expect(log.groupsEnd()).toBeUndefined();
  });

  it('are some thousands at most, in few requests, and none folds what comes after them', async () => {
    const total = 200_000;
    const texts = ['##[group]A', 'a', '##[endgroup]'];
    const ask = searching((number) => texts[number % 3]!, total);
    const { log } = make(ask, total);
    await log.findGroups();
    flush();
    expect(log.marks()).toHaveLength(2 * MOST_MARKS);
    expect(log.marks().at(-1)).toMatchObject({ number: 3 * MOST_MARKS - 1, isEnd: true });
    expect(log.groupsEnd()).toBe(3 * MOST_MARKS);
    expect(ask.mock.calls.length).toBeLessThanOrEqual(2 * MOST_LOOKS);
  });

  it('are not looked for without end among lines that only name them', async () => {
    const total = 200_000;
    const ask = searching((n) => (n === 0 ? '##[group]A' : 'x ##[group] ##[endgroup]'), total);
    const { log } = make(ask, total);
    await log.findGroups();
    flush();
    expect(ask).toHaveBeenCalledTimes(2 * MOST_LOOKS);
    // Its end can be anywhere behind that, so it would fold everything.
    expect(log.marks()).toHaveLength(1);
    expect(groupsOf(log.marks(), { from: 0, to: total }, log.groupsEnd())).toEqual([]);
    expect(log.groupsEnd()).toBe(1000 * MOST_LOOKS);
  });

  it('are as few when they come while the job runs, and each is there once', async () => {
    const all = Array.from({ length: 30 }, (_, at) =>
      Array.from({ length: 1000 }, (_, n) => line(at * 1000 + n, '##[group]A')),
    );
    let turn = 0;
    const ask = vi.fn<Ask>(({ q }) => {
      // The search finds what came in as new lines too.
      if (q) return Promise.resolve(answer({ lines: all[0]!, next: 1000, is_complete: true }));
      const lines = all[turn]!;
      turn += 1;
      return Promise.resolve(answer({ lines, next: turn * 1000, is_complete: turn === 30 }));
    });
    const { log } = make(ask, 0);
    await log.follow();
    await log.findGroups();
    flush();
    expect(log.marks()).toHaveLength(2 * MOST_MARKS);
    expect(new Set(log.marks().map(({ number }) => number)).size).toBe(2 * MOST_MARKS);
    expect([log.groupsEnd(), log.total()]).toEqual([2 * MOST_MARKS, 30_000]);
  });
});

describe('following a log', () => {
  it('goes on where it was after a lost connection', async () => {
    const steps = [
      () => answer({ lines: lines(2, 4), next: 4 }),
      () => Promise.reject(lost()),
      () => Promise.reject(lost()),
      () => answer({ lines: lines(4, 5), next: 5, is_complete: true }),
    ];
    const ask = vi.fn<Ask>(async () => steps.shift()!());
    const { log, slept } = make(ask, 2);
    await log.follow();
    flush();
    expect(ask.mock.calls.map(([{ from }]) => from)).toEqual([2, 4, 4, 4]);
    expect(slept).toEqual([1000, 2000]);
    expect([log.total(), log.following(), log.firstOf(1)]).toEqual([5, 'over', 2]);
  });

  it('goes on behind new lines that are damaged', async () => {
    const steps = [
      answer({ lines: [], next: 3 }),
      answer({ lines: lines(5, 6), next: 6, is_complete: true }),
    ];
    const ask = vi.fn<Ask>(() => Promise.resolve(steps.shift()!));
    const { log } = make(ask, 2);
    await log.follow();
    flush();
    expect(ask.mock.calls.map(([{ from }]) => from)).toEqual([2, 3]);
    expect([log.total(), log.damageAt(2), log.damageAt(5)]).toEqual([
      6,
      { from: 2, to: 5 },
      undefined,
    ]);
  });

  it('notices at once that the network is gone, and goes on when it is back', async () => {
    let turn = 0;
    const ask = vi.fn<Ask>((_, signal) => {
      turn += 1;
      if (turn > 1) return Promise.resolve(answer({ next: 0, is_complete: true }));
      return new Promise((_, reject) => {
        signal!.addEventListener('abort', () => reject(new DOMException('x', 'AbortError')));
      });
    });
    const { log, slept } = make(ask, 0);
    const done = log.follow();
    log.cut();
    await done;
    expect([turn, slept]).toEqual([2, [15_000]]);
  });

  it('asks again as late as the server says when it has no place', async () => {
    const steps = [answer({ next: 0, again_ms: 3000 }), answer({ next: 0, is_complete: true })];
    const { log, slept } = make(() => Promise.resolve(steps.shift()!), 0);
    await log.follow();
    expect(slept).toEqual([3000]);
  });

  it('asks nothing while nobody can see it', async () => {
    let looks = 0;
    const ask = vi.fn<Ask>(() => Promise.resolve(answer({ is_complete: true })));
    const { log } = make(ask, 0, () => (looks += 1) < 4);
    await log.follow();
    expect([looks, ask.mock.calls.length]).toEqual([4, 1]);
  });

  it('ends when the log is gone, and when the page is left', async () => {
    const gone = () => Promise.reject(new ApiError('status', 'Gone', 410));
    const { log } = make(gone, 0);
    await log.follow();
    flush();
    expect(log.following()).toBe('gone');
    const other = make(neverThere, 0).log;
    const done = other.follow();
    other.stop();
    await done;
  });
});

const neverThere: Ask = () => Promise.reject(lost());
