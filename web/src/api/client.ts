import { createSignal } from 'solid-js';
import * as t from '#texts/common';
import { wordsFor } from './words';

/** Why there is no answer to use. */
export type ApiErrorKind =
  /** No answer at all: the server is down, the network is gone, or it took too long. */
  | 'unreachable'
  /** The server answered with an error status. */
  | 'status'
  /** The answer is not what the interface expects, such as a page from a proxy. */
  | 'format'
  /** The browser is signed in as another account than the one that this page shows. */
  | 'account';

/** The facts in a message, such as `{ what: 'agents', most: 50 }`. */
export type Values = Readonly<Record<string, string | number>>;

/** Its `message` is in the language of the interface. */
export class ApiError extends Error {
  override name = 'ApiError';
  /**
   * What went wrong, to tell errors apart and to translate them: one of those in
   * `server/src/errors/codes.txt`, or `unreachable` or `bad-format`, which the browser finds itself.
   * An answer from something else, such as a proxy, has none.
   */
  readonly code: string | undefined;
  readonly values: Values;

  constructor(
    readonly kind: ApiErrorKind,
    message: string,
    /** The HTTP status, or 0 without an answer. */
    readonly status = 0,
    options: ErrorOptions & { code?: string; values?: Values } = {},
  ) {
    super(message, options);
    this.code = options.code;
    this.values = options.values ?? {};
  }
}

interface Options<T> {
  /** Turns the JSON into a value, or throws if it does not fit. An empty answer is `undefined`. */
  read: (json: unknown) => T;
  signal?: AbortSignal;
  /** Milliseconds until the server counts as unreachable. */
  timeout?: number;
  /** The server may do it only for the account that this page shows. */
  mine?: boolean;
}

/** The header in which answers about pages say for whom they are: an id, or `0` for nobody. */
const FOR_WHOM = 'Blood-Source-Account';
/** The account of this page. It is that of the first answer, and only a new load changes it. */
let shown: string | undefined;
const [otherReader, setOtherReader] = createSignal(false);
export { otherReader };
let onOther: (error: ApiError) => void = () => {};
let onFirstAccount: ((whom: string) => void) | undefined;

/** `then` hears of each answer that is for somebody else. Such an answer never reaches a page. */
export function watchAccount(then: typeof onOther) {
  onOther = then;
}

/** Calls `then` once with the `Blood-Source-Account` header of the first answer (`"0"` for nobody). */
export function watchFirstAccount(then: (whom: string) => void): () => void {
  if (shown !== undefined) {
    then(shown);
    return () => {};
  }
  onFirstAccount = then;
  return () => {
    if (onFirstAccount === then) onFirstAccount = undefined;
  };
}

/** For tests: as after a load of the page. */
export function forgetAccount() {
  shown = undefined;
  onFirstAccount = undefined;
  setOtherReader(false);
}

/**
 * Gets JSON from the server. It asks once: trying again is up to the caller, who can show it.
 * Fails with an ApiError, or with the reason of `signal` when that was aborted.
 */
export function getJson<T>(path: string, options: Options<T>): Promise<T> {
  return ask(path, {}, options);
}

export type Method = 'POST' | 'PUT' | 'PATCH' | 'DELETE';

/** Sends something that changes the server, once, and fails like getJson. */
export function sendJson<T>(
  method: Method,
  path: string,
  body: object | undefined,
  options: Options<T>,
): Promise<T> {
  const init = body && {
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  };
  return ask(path, { method, ...init }, options);
}

async function ask<T>(path: string, init: RequestInit, options: Options<T>): Promise<T> {
  return (await askWhole(path, init, options)).value;
}

/** The same with the answer itself, for its headers and the address it came from. */
export async function askWhole<T>(
  path: string,
  init: RequestInit,
  options: Options<T>,
): Promise<{ value: T; response: Response; size: number }> {
  const { read, signal, timeout = 10_000, mine } = options;
  const limit = AbortSignal.timeout(timeout);

  let response: Response;
  let text: string;
  try {
    response = await fetch(path, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...init.headers,
        ...(mine && shown ? { [FOR_WHOM]: shown } : {}),
      },
      signal: signal ? AbortSignal.any([signal, limit]) : limit,
    });
    text = await response.text();
  } catch (cause) {
    signal?.throwIfAborted();
    throw new ApiError('unreachable', t.noResponse, 0, {
      code: 'unreachable',
      cause,
    });
  }

  const value = await understand(response, text, read, signal);
  return { value, response, size: text.length };
}

/** What of an answer counts, however the browser asked for it. */
type Answer = Pick<Response, 'status' | 'ok' | 'statusText'> & { headers?: Pick<Headers, 'get'> };

/** The value in an answer that has come whole, or the error that it is. */
async function understand<T>(
  response: Answer,
  text: string,
  read: (json: unknown) => T,
  signal?: AbortSignal,
): Promise<T> {
  const whom = response.headers?.get(FOR_WHOM);
  const wasUnknown = shown === undefined;
  const json = parse(text);
  if ((whom && whom !== (shown ??= whom)) || codeOf(json) === OTHER) {
    setOtherReader(true);
    const error = await otherAccount(response.status);
    onOther(error);
    throw error;
  }
  if (wasUnknown && whom) {
    const tell = onFirstAccount;
    onFirstAccount = undefined;
    tell?.(whom);
  }

  if (!response.ok) {
    const [code, values] = [codeOf(json), valuesOf(json)];
    const said = await wordsFor(code, values, messageOf(json) ?? response.statusText);
    signal?.throwIfAborted();
    throw new ApiError('status', said, response.status, { code, values });
  }
  try {
    return read(json);
  } catch (cause) {
    throw new ApiError('format', t.otherAnswer, response.status, {
      code: 'bad-format',
      cause,
    });
  }
}

/** Without any progress for so long, nobody answers any more. */
const STALLED_MS = 60_000;

/**
 * Sends a file, once, and says how much of it is on its way: `fetch` cannot do that. Fails like
 * getJson.
 */
export async function sendFile<T>(
  path: string,
  file: Blob,
  options: Pick<Options<T>, 'read'> & { signal: AbortSignal; onSent: (bytes: number) => void },
): Promise<T> {
  const { read, signal, onSent } = options;
  signal.throwIfAborted();
  const request = new XMLHttpRequest();
  const isWhole = await new Promise<boolean>((resolve) => {
    let timer: ReturnType<typeof setTimeout>;
    const wait = () => {
      clearTimeout(timer);
      timer = setTimeout(() => request.abort(), STALLED_MS);
    };
    const stop = () => request.abort();
    request.upload.onprogress = ({ loaded }) => {
      wait();
      onSent(loaded);
    };
    request.onloadend = () => {
      clearTimeout(timer);
      signal.removeEventListener('abort', stop);
      resolve(request.status !== 0);
    };
    signal.addEventListener('abort', stop);
    request.open('POST', path);
    request.setRequestHeader('Accept', 'application/json');
    // What it is, the server finds out itself.
    request.setRequestHeader('Content-Type', 'application/octet-stream');
    if (shown) request.setRequestHeader(FOR_WHOM, shown);
    wait();
    request.send(file);
  });
  signal.throwIfAborted();
  if (!isWhole) throw new ApiError('unreachable', t.noResponse, 0, { code: 'unreachable' });
  const { status, statusText } = request;
  const headers = { get: (name: string) => request.getResponseHeader(name) };
  const answer = { status, statusText, headers, ok: status >= 200 && status < 300 };
  return understand(answer, request.responseText, read, signal);
}

const OTHER = 'other-account';
const otherAccount = async (status: number) =>
  new ApiError('account', await wordsFor(OTHER, {}, t.otherAnswer), status, { code: OTHER });

function parse(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

const isObject = (json: unknown): json is Record<string, unknown> =>
  typeof json === 'object' && json !== null;
const textOf = (json: unknown, name: string) => {
  const found = isObject(json) ? json[name] : undefined;
  return typeof found === 'string' && found ? found : undefined;
};

/** Errors of the server are JSON with a `message`, as in the API of Forgejo. */
const messageOf = (json: unknown) => textOf(json, 'message');
const codeOf = (json: unknown) => textOf(json, 'code');

/** What is neither a text nor a number is left out. */
function valuesOf(json: unknown): Values {
  if (!isObject(json) || !isObject(json.values)) return {};
  return Object.fromEntries(
    Object.entries(json.values).filter(
      (entry): entry is [string, string | number] =>
        typeof entry[1] === 'string' || typeof entry[1] === 'number',
    ),
  );
}

/** Whether the server refuses the name of an account or a repository. */
export const isAboutName = ({ code }: ApiError) => code?.startsWith('name-') ?? false;

/** Which text the server refuses because of its length or its characters, in its words. */
export const badText = ({ code, values }: ApiError) =>
  code === 'bad-text' ? values.what : code === 'text-too-long' ? values.field : undefined;

/** The sentence for an error that has nothing to do with what the person did. */
export function inWords(error: unknown): string {
  if (!(error instanceof ApiError)) throw error;
  if (error.kind === 'unreachable') return t.notRespondingNow;
  return error.message || t.httpError({ status: error.status });
}
