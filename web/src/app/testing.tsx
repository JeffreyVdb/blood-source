import { render } from '@solidjs/web';
import { expect, vi } from 'vitest';
import { Frame } from './Frame';
import { Router } from './router';

/** For tests: the whole interface at an address, on a server that answers as the test says. */

type Answer = Response | Promise<Response>;
type Handler = (body: unknown) => Answer;

/** An answer for each `METHOD /path`. Nobody is signed in unless the test says so. */
export function serve(answers: Record<string, Handler>) {
  const all: Record<string, Handler> = {
    'GET /api/blood-source/v1/session': () => problem(401, 'Sign in first.'),
    ...answers,
  };
  const fetch = vi.fn(async (path: string, init: RequestInit = {}) => {
    const key = `${init.method ?? 'GET'} ${path}`;
    const handler = all[key];
    if (!handler) throw new Error(`The test has no answer for ${key}`);
    return handler(typeof init.body === 'string' ? JSON.parse(init.body) : undefined);
  });
  vi.stubGlobal('fetch', fetch);
  return fetch;
}

export const problem = (status: number, message: string, code?: string) =>
  Response.json({ message, url: '', code, values: {} }, { status });

let close: (() => void) | undefined;

/** Opens the interface at an address, as a browser does. */
export function open(path: string) {
  vi.stubGlobal('scrollTo', vi.fn());
  window.history.replaceState(null, '', path);
  const root = document.body.appendChild(document.createElement('div'));
  close = render(() => <Router>{Frame}</Router>, root);
}

export function shut() {
  close?.();
  close = undefined;
  document.body.replaceChildren();
  vi.unstubAllGlobals();
}

export const text = () => document.querySelector('main')?.textContent ?? '';
// Lazy pages may have to be compiled on their first request.
export const waitFor = (check: () => void) => vi.waitFor(check, { timeout: 30_000 });

export const shows = (words: string) => waitFor(() => expect(text()).toContain(words));

/** The button or link with these words. */
export function control(words: string): HTMLElement {
  const found = [...document.querySelectorAll<HTMLElement>('button, a')].find(
    (element) => element.textContent?.trim() === words,
  );
  if (!found) throw new Error(`No button or link says ${words}`);
  return found;
}

/** The field with this label. */
export function field(label: string): HTMLInputElement {
  const found = [...document.querySelectorAll('label')].find(
    (l) => l.textContent?.trim() === label,
  );
  if (!found?.control) throw new Error(`No field is called ${label}`);
  return found.control as HTMLInputElement;
}
