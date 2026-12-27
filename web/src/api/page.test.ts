import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import {
  change,
  entryWith,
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

/** A server that finds something only with patience, and has no room to keep it. */
function forgetful(plain: object, patient: object) {
  fetch.mockImplementation(async (path) =>
    path.endsWith('patient=1') ? answer(patient, '"p"') : answer(plain, '"1"'),
  );
}

it('takes the patient answer itself as the page, and asks once', async () => {
  forgetful({ page: 'x', last: null }, { page: 'x', last: 'found' });
  const entry = openPage('/a/b?q=1');
  await entry.ask();
  await Promise.all([entry.askPatiently(), entry.askPatiently()]);
  expect(asked()).toEqual(['/page/a/b?q=1', '/page/a/b?q=1&patient=1']);
  expect(entry.peek()).toEqual({ data: { page: 'x', last: 'found' }, final: true });
  // The plain answer is still the same, so what was found stays.
  vi.advanceTimersByTime(5000);
  await entry.ask();
  expect(entry.peek().data).toEqual({ page: 'x', last: 'found' });
  await entry.askPatiently();
  expect(asked()).toHaveLength(3);
});

it('does not ask again when patience found nothing either', async () => {
  forgetful({ page: 'x', last: null }, { page: 'x', last: null });
  const entry = openPage('/a/b');
  const before = (await entry.ask()).data;
  await entry.askPatiently();
  await entry.askPatiently();
  expect(asked()).toHaveLength(2);
  expect(entry.peek().final).toBe(true);
  expect(entry.peek().data).toBe(before);
  expect(entryWith(before as object)).toBe(entry);
});

it('does not put a patient answer in the place of a newer page', async () => {
  let old: (response: Response) => void = () => {};
  fetch.mockImplementationOnce(async () => answer({ page: 'x', last: null }, '"0"'));
  const entry = openPage('/a/b');
  entry.shown = 1;
  await entry.ask();
  fetch.mockReturnValueOnce(new Promise((resolve) => (old = resolve)));
  const patient = entry.askPatiently();
  forgetful({ page: 'new', last: null }, { page: 'new', last: 'found' });
  await forget('/a');
  // The new page lacks it too, and does not wait for the question about the old one.
  await entry.askPatiently();
  old(answer({ page: 'x', last: 'old' }));
  await patient;
  expect(entry.peek().data).toEqual({ page: 'new', last: 'found' });
});

it('keeps the page when the patient question fails, and lets another visit ask again', async () => {
  forgetful({ page: 'x', last: null }, {});
  const entry = openPage('/a/b');
  await entry.ask();
  fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'));
  await entry.askPatiently();
  expect(entry.peek()).toEqual({ data: { page: 'x', last: null } });
  forgetful({ page: 'x', last: null }, { page: 'x', last: 'found' });
  await entry.askPatiently();
  expect(entry.peek().data).toEqual({ page: 'x', last: 'found' });
});
