import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import {
  askAgain,
  change,
  fetchPage,
  forget,
  forgetOnLeaving,
  forgetAllAtOnce,
  openPage,
  pageAddress,
} from './page';

const answer = (body: object, etag = '') =>
  Response.json(body, etag ? { headers: { ETag: etag } } : undefined);
const fetch = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>();
const asked = () => fetch.mock.calls.map(([path]) => path.replace('/api/blood-source/v1', ''));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['performance'] });
  forgetAllAtOnce();
  vi.stubGlobal(
    'fetch',
    fetch.mockReset().mockImplementation(async () => answer({ page: 'x' })),
  );
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('asks for the address of the page, with plain slashes and without one at the end', () => {
  expect(pageAddress('/')).toBe('/');
  expect(pageAddress('/ada/engine/', '?page=2')).toBe('/ada/engine?page=2');
  expect(pageAddress('/ada/engine/src/branch/feature%2Fx')).toBe(
    '/ada/engine/src/branch/feature/x',
  );
});

it('asks once for the same page, also when it was there a moment ago', async () => {
  await Promise.all([fetchPage('/a/b'), fetchPage('/a/b')]);
  await fetchPage('/a/b');
  expect(asked()).toEqual(['/page/a/b']);
  vi.advanceTimersByTime(5000);
  await fetchPage('/a/b');
  expect(asked()).toHaveLength(2);
});

it('changes nothing when the server says the same', async () => {
  fetch.mockImplementation(async () => answer({ page: 'x' }, '"1"'));
  const before = await fetchPage('/a/b');
  vi.advanceTimersByTime(5000);
  expect(await fetchPage('/a/b')).toBe(before);
});

it('keeps what it knows when the server is gone, and drops it when it may not be seen', async () => {
  await fetchPage('/a/b');
  vi.advanceTimersByTime(5000);
  fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'));
  const old = await fetchPage('/a/b');
  expect(old).toMatchObject({ data: { page: 'x' }, error: { kind: 'unreachable' } });
  vi.advanceTimersByTime(5000);
  fetch.mockImplementationOnce(async () => Response.json({ message: 'No' }, { status: 404 }));
  const gone = await fetchPage('/a/b');
  expect(gone.data).toBeUndefined();
  expect(gone.error).toMatchObject({ status: 404, message: 'No' });
});

it('forgets after a change what is below an address, and asks again for what is shown', async () => {
  const shown = openPage('/ada/engine');
  shown.shown = 1;
  await fetchPage('/ada/engine');
  await fetchPage('/ada/engine/tags');
  await fetchPage('/ada/engine-two');
  fetch.mockClear();
  await change(
    'PATCH',
    '/api/v1/repos/ada/engine',
    { description: 'New' },
    { forget: ['/ada/engine'] },
  );
  expect(asked()).toEqual(['/api/v1/repos/ada/engine', '/page/ada/engine']);
  await fetchPage('/ada/engine-two');
  expect(asked()).toHaveLength(2);
  await fetchPage('/ada/engine/tags');
  expect(asked()).toHaveLength(3);
});

it('does not believe an answer to a question from before a change', async () => {
  let old: (response: Response) => void = () => {};
  fetch.mockReturnValueOnce(new Promise((resolve) => (old = resolve)));
  const entry = openPage('/a/b');
  entry.shown = 1;
  fetch.mockImplementation(async () => answer({ page: 'new' }));
  const again = forget('/a');
  old(answer({ page: 'old' }));
  await again;
  await entry.ask();
  expect(entry.peek().data).toEqual({ page: 'new' });
});

it('says where a page has moved to, and knows it there', async () => {
  const response = answer({ page: 'x' });
  Object.defineProperties(response, {
    redirected: { value: true },
    url: { value: 'http://localhost/api/blood-source/v1/page/ada/new?a=1' },
  });
  fetch.mockResolvedValueOnce(response);
  expect((await fetchPage('/ada/old')).moved).toBe('/ada/new?a=1');
  await fetchPage('/ada/new?a=1');
  expect(fetch).toHaveBeenCalledTimes(1);
});

it('keeps a page whose subject is gone until it leaves the screen', async () => {
  fetch.mockImplementation(async () => answer({ page: 'x' }));
  const entry = openPage('/org/a');
  entry.shown = 1;
  await entry.ask();
  await fetchPage('/');
  fetch.mockClear();
  forgetOnLeaving();
  expect(entry.peek().data).toEqual({ page: 'x' });
  expect(fetch).not.toHaveBeenCalled();
  entry.hide();
  await fetchPage('/org/a');
  await fetchPage('/');
  expect(fetch).toHaveBeenCalledTimes(2);
});

/** An answer that comes when the test says so. */
function later() {
  let come: (response: Response) => void = () => {};
  fetch.mockReturnValueOnce(new Promise((resolve) => (come = resolve)));
  return (response: Response) => come(response);
}

it('takes nothing from an answer that comes too late, not its ETag either', async () => {
  const entry = openPage('/a/b');
  entry.shown = 1;
  await entry.ask();
  const old = later();
  const first = entry.askNow();
  fetch.mockImplementation(async () => answer({ page: 'new' }, '"new"'));
  await entry.askNow();
  old(answer({ page: 'old' }, '"old"'));
  await first;
  // The server goes back to what it said before. That is no answer that is there already.
  fetch.mockImplementation(async () => answer({ page: 'old' }, '"old"'));
  await entry.askNow();
  expect(entry.peek().data).toEqual({ page: 'old' });
});

it('does not take a page to another address because of an answer that comes too late', async () => {
  const entry = openPage('/ada/old');
  await entry.ask();
  const old = later();
  const first = entry.askNow();
  await entry.askNow();
  const response = answer({ page: 'x', of: 'before' });
  Object.defineProperties(response, {
    redirected: { value: true },
    url: { value: 'http://localhost/api/blood-source/v1/page/ada/new' },
  });
  old(response);
  await first;
  expect(entry.peek().moved).toBeUndefined();
  fetch.mockClear();
  const there = await fetchPage('/ada/new');
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(there.data).toEqual({ page: 'x' });
});

it('tries again after an answer that is not from the server, and keeps the page meanwhile', async () => {
  const entry = openPage('/a/b');
  entry.shown = 1;
  await entry.ask();
  fetch.mockImplementationOnce(async () => new Response('<h1>Proxy</h1>'));
  await entry.askNow();
  expect(entry.peek()).toMatchObject({ data: { page: 'x' }, error: { kind: 'format' } });
  askAgain();
  await entry.ask();
  expect(entry.peek().error).toBeUndefined();
});
