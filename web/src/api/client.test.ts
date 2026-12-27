import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, getJson } from './client';

const answer = (body: string, init?: ResponseInit) =>
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(body, init)),
  );
const read = (json: unknown) => {
  if (typeof json !== 'object' || json === null) throw new TypeError('no object');
  return json;
};
/** Like fetch without an answer: it ends only when its signal does. */
const silence = () =>
  vi.stubGlobal(
    'fetch',
    vi.fn(
      (_path: string, init: RequestInit) =>
        new Promise((_resolve, reject) => {
          init.signal?.addEventListener('abort', () => reject(init.signal?.reason));
        }),
    ),
  );
const failure = async (work: Promise<unknown>) => {
  const error = await work.then(
    () => undefined,
    (reason: unknown) => reason,
  );
  expect(error).toBeInstanceOf(ApiError);
  return error as ApiError;
};

afterEach(() => vi.unstubAllGlobals());

describe('getJson', () => {
  it('reads the answer', async () => {
    answer('{"a":1}');
    expect(await getJson('/x', { read })).toEqual({ a: 1 });
  });

  it('gives the status and the message of an error', async () => {
    answer('{"message":"No such thing"}', { status: 404 });
    expect(await failure(getJson('/x', { read }))).toMatchObject({
      kind: 'status',
      status: 404,
      message: 'No such thing',
    });
  });

  it('gives the code and the values of an error', async () => {
    answer('{"message":"At most 50","code":"too-many","values":{"what":"agents","most":50}}', {
      status: 409,
    });
    expect(await failure(getJson('/x', { read }))).toMatchObject({
      code: 'too-many',
      values: { what: 'agents', most: 50 },
    });
  });

  it('takes only codes and values of the right kind', async () => {
    for (const [body, values] of [
      ['{"message":"No"}', {}],
      ['{"code":7,"values":[]}', {}],
      ['{"code":"","values":"x"}', {}],
      ['{"code":null,"values":{"a":1,"b":null,"c":{},"d":"e"}}', { a: 1, d: 'e' }],
      ['null', {}],
      ['<h1>', {}],
    ] as const) {
      answer(body, { status: 400 });
      const error = await failure(getJson('/x', { read }));
      expect([error.code, error.values]).toEqual([undefined, values]);
    }
  });

  it('gives the status of an error that is not JSON', async () => {
    answer('<h1>Bad gateway</h1>', { status: 502, statusText: 'Bad Gateway' });
    expect(await failure(getJson('/x', { read }))).toMatchObject({
      kind: 'status',
      status: 502,
      message: 'Bad Gateway',
    });
  });

  it('tells a page from a JSON answer', async () => {
    answer('<!doctype html>');
    expect(await failure(getJson('/x', { read }))).toMatchObject({
      kind: 'format',
      status: 200,
      code: 'bad-format',
    });
  });

  it('asks once when the server does not answer', async () => {
    const fetch = vi.fn(async () => Promise.reject(new TypeError('Failed to fetch')));
    vi.stubGlobal('fetch', fetch);
    expect(await failure(getJson('/x', { read }))).toMatchObject({
      kind: 'unreachable',
      code: 'unreachable',
    });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it('gives up after the time limit', async () => {
    silence();
    expect(await failure(getJson('/x', { read, timeout: 5 }))).toMatchObject({
      kind: 'unreachable',
    });
  });

  it('passes an abort on as it is, not as an error of the server', async () => {
    silence();
    const abort = new AbortController();
    const work = getJson('/x', { read, signal: abort.signal });
    abort.abort();
    await expect(work).rejects.toMatchObject({ name: 'AbortError' });
  });
});
