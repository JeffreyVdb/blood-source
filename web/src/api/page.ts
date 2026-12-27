import { createSignal } from 'solid-js';
import { ApiError, askWhole, sendJson, type Method } from './client';
import { share } from './share';

/**
 * The answers of the server about pages, by address. A page that was open is there at once when
 * somebody returns to it, and asked for again in the background. docs/WEB.md says what the
 * server promises. Pages read this through `usePage` in src/app/use-page.ts.
 */

export const BASE = '/api/blood-source/v1';

export interface PageState<T = unknown> {
  /** What the server last said. It stays while the server does not respond. */
  data?: T;
  error?: ApiError;
  /** There is nothing yet, and it takes so long that people want to see something happen. */
  slow?: boolean;
  /** What `data` lacks, it will not get: the server was asked for it with patience already. */
  final?: boolean;
  /** The server knows this page by another address: an account or repository was renamed. */
  moved?: string;
}

/** After this long without an answer, the page shows its shape. */
export const SLOW_MS = 1000;
/** An answer this fresh is not asked for again: it was fetched a moment ago, for a link. */
const FRESH_MS = 3000;
/** Comparing two versions of a large repository can take a while. */
const TIMEOUT_MS = 60_000;
const MOST_PAGES = 100;
/** In characters of JSON. */
const MOST_SIZE = 30_000_000;

export class PageEntry {
  readonly state: () => PageState;
  private readonly set: (state: PageState) => void;
  size = 0;
  /** How many parts of the interface show it now. */
  shown = 0;
  /** What it is about is gone, so nobody may find it here once it is off the screen. */
  isLast = false;
  private etag: string | null = null;
  private asked = -Infinity;
  private flight?: Promise<PageState>;
  /** The question that takes its time, and the data that it is to complete. */
  private patience?: { for: unknown };
  private now: PageState = {};

  constructor(readonly address: string) {
    const [state, set] = createSignal<PageState>(this.now);
    this.state = state;
    this.set = (next) => {
      this.now = next;
      set(() => next);
    };
  }

  /** What is known now, also before the signal has told those who read it. */
  peek(): PageState {
    return this.now;
  }

  /** Asks the server unless it said something a moment ago. One question at a time. */
  ask(): Promise<PageState> {
    if (this.flight) return this.flight;
    const { data, error } = this.now;
    const isFresh = performance.now() - this.asked < FRESH_MS;
    if ((data || error) && isFresh) return Promise.resolve(this.now);
    return this.askNow();
  }

  /** Asks although there is an answer: something changed. An older question no longer counts. */
  askNow(): Promise<PageState> {
    this.asked = performance.now();
    const flight: Promise<PageState> = this.fetch().then((next): PageState | Promise<PageState> => {
      if (this.flight !== flight) return this.flight ?? this.now;
      this.flight = undefined;
      if (next !== this.now) this.set(next);
      tidy();
      return next;
    });
    this.flight = flight;
    return flight;
  }

  /**
   * Asks once more for a page that lacks something, and gives the server time to find it. What comes
   * back is the page itself, because the server need not have room to keep what it found.
   */
  async askPatiently(): Promise<void> {
    const { data, final } = this.now;
    if (!data || final || this.patience?.for === data) return;
    const patience = { for: data };
    this.patience = patience;
    const more = `${this.address.includes('?') ? '&' : '?'}patient=1`;
    const answer = await this.get(more).catch((error: unknown) => {
      // The page says what it knows, and another visit asks again.
      if (error instanceof ApiError) return undefined;
      throw error;
    });
    if (this.patience !== patience) return;
    this.patience = undefined;
    // The page can be another one meanwhile. That asks for itself if it lacks something.
    if (!answer || this.now.data !== data) return;
    this.size = answer.size;
    // The ETag stays that of the plain answer: as long as that is the same, this one is as good.
    this.set({ ...this.now, data: share(data, answer.value), final: true });
    tidy();
  }

  /** The next question starts from nothing. */
  drop() {
    this.patience = undefined;
    this.flight = undefined;
    this.etag = null;
    this.asked = -Infinity;
    this.size = 0;
    this.set({});
  }

  /** Shows the shape of the page if there is still nothing to show. */
  hurry() {
    const { data, error, slow } = this.now;
    if (!data && !error && !slow) this.set({ slow: true });
  }

  /** A part of the interface shows it no longer. */
  hide() {
    this.shown -= 1;
    if (this.shown === 0 && this.isLast && entries.get(this.address) === this) {
      entries.delete(this.address);
    }
  }

  /** Takes over the answer that was given for an address that led here. */
  adopt(from: PageEntry, state: PageState) {
    this.etag = from.etag;
    this.asked = from.asked;
    this.size = from.size;
    this.set({ data: state.data });
  }

  private async fetch(): Promise<PageState> {
    try {
      const { value, response, size } = await this.get();
      const etag = response.headers?.get('ETag') ?? null;
      const { data, error } = this.now;
      if (data && !error && etag && etag === this.etag) return this.now;
      this.etag = etag;
      this.size = size;
      const state: PageState = { data: share(data, value) };
      if (state.data === data && this.now.final) state.final = true;
      const moved = this.movedTo(response);
      if (!moved) return state;
      const there = entryFor(moved);
      if (!there.peek().data) there.adopt(this, state);
      return { ...state, moved };
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      // Without a server, what it said before is still the best there is.
      return error.kind === 'status' ? { error } : { data: this.now.data, error };
    }
  }

  private get(more = '') {
    const address = `${BASE}/page${this.address}${more}`;
    return askWhole(address, {}, { read: readPage, timeout: TIMEOUT_MS });
  }

  private movedTo(response: Response): string | undefined {
    if (!response.redirected) return undefined;
    const url = new URL(response.url);
    const base = `${BASE}/page`;
    const address = url.pathname.slice(base.length) + url.search;
    return url.pathname.startsWith(`${base}/`) && address !== this.address ? address : undefined;
  }
}

function readPage(json: unknown): object {
  if (typeof json !== 'object' || json === null || !('page' in json))
    throw new TypeError('No page');
  return json;
}

/** In the order in which they were last used. */
const entries = new Map<string, PageEntry>();

function entryFor(address: string): PageEntry {
  const entry = entries.get(address) ?? new PageEntry(address);
  entries.delete(address);
  entries.set(address, entry);
  return entry;
}

function tidy() {
  let size = 0;
  for (const entry of entries.values()) size += entry.size;
  for (const [address, entry] of entries) {
    if (entries.size <= MOST_PAGES && size <= MOST_SIZE) return;
    if (entry.shown > 0) continue;
    size -= entry.size;
    entries.delete(address);
  }
}

/** The address that the server is asked about: without a slash at the end, and `/` as itself. */
export function pageAddress(path: string, search = ''): string {
  const plain = path.replace(/%2F/gi, '/').replace(/\/+$/, '');
  return (plain || '/') + search;
}

/** For a page that is about to be on the screen. */
export function openPage(address: string): PageEntry {
  const entry = entryFor(address);
  void entry.ask();
  return entry;
}

/** The page that has this answer. Of several, the one that was used last. */
export function entryWith(data: object): PageEntry | undefined {
  return [...entries.values()].reverse().find((entry) => entry.peek().data === data);
}

/** For a link that somebody may follow, or for something that a part of the interface needs. */
export function fetchPage<T>(address: string): Promise<PageState<T>> {
  return entryFor(address).ask() as Promise<PageState<T>>;
}

/**
 * Forgets all pages below an address, such as `/ada/engine`, and asks again for those on the
 * screen, which stay until the answer is there. Without an address it forgets everything.
 */
export async function forget(below = ''): Promise<void> {
  const again: Promise<unknown>[] = [];
  for (const [address, entry] of entries) {
    const path = address.split('?')[0] ?? '';
    if (below && path !== below && !path.startsWith(`${below}/`)) continue;
    if (entry.shown > 0) {
      again.push(entry.askNow());
    } else {
      entry.drop();
      entries.delete(address);
    }
  }
  await Promise.all(again);
}

/**
 * Forgets everything, and what is on the screen when it leaves it. For after something is gone
 * whose page is still there: asking for that again would only show an error on the way out.
 */
export function forgetOnLeaving(): void {
  for (const [address, entry] of entries) {
    if (entry.shown > 0) entry.isLast = true;
    else entries.delete(address);
  }
}

/** After the network comes back: asks for what is on the screen without a good answer. */
export function askAgain(): void {
  for (const entry of entries.values()) {
    if (entry.shown > 0 && entry.peek().error?.kind === 'unreachable') void entry.askNow();
  }
}

/**
 * Changes something on the server, then forgets the pages that may show it: `forget` names the
 * addresses above them. It is done when the page on the screen shows the change. Fails with an
 * ApiError, whose words come from `inWords`.
 */
export async function change<T = undefined>(
  method: Method,
  path: string,
  body: object | undefined,
  options: { forget: string[]; read?: (json: unknown) => T; timeout?: number },
): Promise<T> {
  const read = options.read ?? (() => undefined as T);
  const answer = await sendJson(method, path, body, { read, timeout: options.timeout ?? 30_000 });
  await Promise.all(options.forget.map((below) => forget(below)));
  return answer;
}

/** For tests: as after a load of the page. */
export function forgetAllAtOnce() {
  entries.clear();
}
