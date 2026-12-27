/** Why there is no answer to use. */
export type ApiErrorKind =
  /** No answer at all: the server is down, the network is gone, or it took too long. */
  | 'unreachable'
  /** The server answered with an error status. */
  | 'status'
  /** The answer is not what the interface expects, such as a page from a proxy. */
  | 'format';

export class ApiError extends Error {
  override name = 'ApiError';

  constructor(
    readonly kind: ApiErrorKind,
    message: string,
    /** The HTTP status, or 0 without an answer. */
    readonly status = 0,
    options?: ErrorOptions,
  ) {
    super(message, options);
  }
}

interface Options<T> {
  /** Turns the JSON into a value, or throws if it does not fit. An empty answer is `undefined`. */
  read: (json: unknown) => T;
  signal?: AbortSignal;
  /** Milliseconds until the server counts as unreachable. */
  timeout?: number;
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
  const { read, signal, timeout = 10_000 } = options;
  const limit = AbortSignal.timeout(timeout);

  let response: Response;
  let text: string;
  try {
    response = await fetch(path, {
      ...init,
      headers: { Accept: 'application/json', ...init.headers },
      signal: signal ? AbortSignal.any([signal, limit]) : limit,
    });
    text = await response.text();
  } catch (cause) {
    signal?.throwIfAborted();
    throw new ApiError('unreachable', 'The server is not responding.', 0, { cause });
  }

  const json = parse(text);
  if (!response.ok) {
    throw new ApiError('status', messageOf(json) ?? response.statusText, response.status);
  }
  try {
    return { value: read(json), response, size: text.length };
  } catch (cause) {
    throw new ApiError('format', 'The response format was not recognized.', response.status, {
      cause,
    });
  }
}

function parse(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

/** Errors of the server are JSON with a `message`, as in the API of Forgejo. */
function messageOf(json: unknown): string | undefined {
  if (typeof json !== 'object' || json === null || !('message' in json)) return undefined;
  return typeof json.message === 'string' && json.message ? json.message : undefined;
}

/** A sentence for an error that has nothing to do with what the person did. */
export function inWords(error: unknown): string {
  if (!(error instanceof ApiError)) throw error;
  if (error.kind === 'unreachable')
    return 'The server is not responding. Check your connection and try again.';
  if (error.kind === 'format') return 'The answer is not from Blood Source. Try again later.';
  return error.message || `The server answered with an error (HTTP ${error.status}).`;
}
