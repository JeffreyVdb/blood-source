import { flush } from 'solid-js';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { EVERY_MS, unread, watchUnread } from './unread';

// The texts of errors load when there is one, which a stopped clock does not wait for.
vi.mock('../../api/words', () => ({ wordsFor: () => Promise.resolve('') }));

let isHidden = false;
let answer: () => Response;
let stop: () => void;
const fetch = vi.fn<(path: string, init: RequestInit) => Promise<Response>>(() =>
  Promise.resolve(answer()),
);
const count = (n: number) => () => Response.json({ new: n }, { headers: { ETag: `"${n}"` } });
const problem = (status: number, code: string) => () =>
  Response.json({ message: '', code }, { status });
const pass = async (ms: number) => {
  await vi.advanceTimersByTimeAsync(ms);
  flush();
};
const see = async (yes: boolean) => {
  isHidden = !yes;
  document.dispatchEvent(new Event('visibilitychange'));
  await pass(0);
};
const sentTag = () => new Headers(fetch.mock.lastCall?.[1].headers).get('If-None-Match');

beforeEach(async () => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', fetch.mockClear());
  vi.spyOn(document, 'hidden', 'get').mockImplementation(() => isHidden);
  isHidden = false;
  answer = count(3);
  stop = watchUnread();
  await pass(0);
});
afterEach(() => {
  stop();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it('asks slowly, with the last ETag, and only while the page can be seen', async () => {
  expect([unread(), fetch.mock.calls.length, sentTag()]).toEqual([3, 1, null]);
  answer = () => new Response(null, { status: 304 });
  await pass(EVERY_MS);
  expect([unread(), fetch.mock.calls.length, sentTag()]).toEqual([3, 2, '"3"']);
  await see(false);
  await pass(10 * EVERY_MS);
  expect(fetch).toHaveBeenCalledTimes(2);
  answer = count(4);
  await see(true);
  expect([unread(), fetch.mock.calls.length]).toEqual([4, 3]);
});

it('keeps the number when a question fails, and waits longer', async () => {
  answer = problem(503, 'busy');
  await pass(EVERY_MS);
  expect([unread(), fetch.mock.calls.length]).toEqual([3, 2]);
  await pass(EVERY_MS);
  expect(fetch).toHaveBeenCalledTimes(2);
  await pass(EVERY_MS);
  expect(fetch).toHaveBeenCalledTimes(3);
});

it('forgets the number of an account that is not the one of this page', async () => {
  for (const other of [problem(412, 'other-account'), problem(401, 'session-ended')]) {
    answer = other;
    await pass(EVERY_MS);
    expect(unread()).toBe(0);
    const { length } = fetch.mock.calls;
    await pass(3 * EVERY_MS);
    expect(fetch.mock.calls.length).toBe(length);
    answer = count(2);
    await see(true);
    expect([unread(), sentTag()]).toEqual([2, null]);
  }
  stop();
  flush();
  expect(unread()).toBe(0);
});
