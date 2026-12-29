import { createSignal } from 'solid-js';
import { ApiError, askWhole } from '../../api/client';

/** How many notifications are unread, for the bell and the list. It belongs to one account and is never kept. */

const PATH = '/api/v1/notifications/new';
/** Between two questions while somebody sees the page. */
export const EVERY_MS = 60_000;
/** After failures it waits twice as long each time, up to this. */
export const LONGEST_MS = 15 * 60_000;
/** Coming back to the tab can bring two events at once. */
const TOGETHER_MS = 1000;

const [unread, setUnread] = createSignal(0);
export { unread };
/** The same before the signal has told those who read it. */
let now = 0;
const say = (count: number) => {
  now = count;
  setUnread(count);
};

let etag: string | null = null;
let wait = EVERY_MS;
let asked = -Infinity;
/** The question that counts. An older one can answer later. */
let last = 0;
let asking: Promise<number> | undefined;
let again = false;
let timer: ReturnType<typeof setTimeout> | undefined;
let isWatching = false;

/** Asks now, as after something was marked, and gives the number. */
export function askUnread(): Promise<number> {
  if (asking) {
    again = true;
    return asking;
  }
  asking = drain();
  return asking;
}

async function drain() {
  try {
    do {
      again = false;
      await ask();
    } while (again);
    return now;
  } finally {
    asking = undefined;
  }
}

async function ask(): Promise<number> {
  const mine = (last += 1);
  asked = performance.now();
  clearTimeout(timer);
  try {
    const { value, response } = await askWhole(
      PATH,
      etag ? { headers: { 'If-None-Match': etag } } : {},
      { read: (json) => (json as { new: number }).new, mine: true },
    );
    if (mine !== last) return now;
    etag = response.headers.get('ETag');
    wait = EVERY_MS;
    say(value);
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    if (mine !== last) return now;
    // Nobody is signed in any more, or somebody else is. Coming back to the tab asks again.
    if (error.kind === 'account' || error.status === 401) {
      forget();
      return now;
    }
    wait = error.status === 304 ? EVERY_MS : Math.min(LONGEST_MS, wait * 2);
  }
  plan();
  return now;
}

function plan() {
  clearTimeout(timer);
  if (isWatching && !document.hidden) timer = setTimeout(() => void askUnread(), wait);
}

function forget() {
  last += 1;
  again = false;
  etag = null;
  wait = EVERY_MS;
  clearTimeout(timer);
  say(0);
}

/** Asks as long as somebody can see the page. Gives how to stop, which forgets the number. */
export function watchUnread(): () => void {
  const left = new AbortController();
  const look = () => {
    if (document.hidden) clearTimeout(timer);
    else if (performance.now() - asked > TOGETHER_MS) void askUnread();
  };
  isWatching = true;
  window.addEventListener('focus', look, { signal: left.signal });
  document.addEventListener('visibilitychange', look, { signal: left.signal });
  if (!document.hidden) void askUnread();
  return () => {
    left.abort();
    isWatching = false;
    forget();
  };
}
