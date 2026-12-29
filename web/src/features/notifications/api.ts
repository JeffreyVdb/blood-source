import { createSignal } from 'solid-js';
import { ApiError, askWhole } from '../../api/client';
import { change } from '../../api/page';
import { share } from '../../api/share';
import { askUnread } from './unread';

export type Reason =
  'author' | 'comment' | 'mention' | 'assign' | 'review_requested' | 'subscribed' | 'watching';

export interface Notice {
  id: number;
  unread: boolean;
  pinned: boolean;
  updated_at: string;
  reason: Reason;
  repository: { full_name: string };
  subject: {
    /** `Repository` is a release. */
    type: 'Issue' | 'Pull' | 'Repository';
    title: string;
    /** Empty for a release. */
    state: 'open' | 'closed' | 'merged' | '';
    html_url: string;
  };
  /** The server knew it no longer when something was to be done with it. */
  gone?: boolean;
}

/** One page of the list, and when the server wrote it. */
export interface Listing {
  /** What it was asked with. */
  path: string;
  items: Notice[];
  total: number;
  at: string | undefined;
}

export const ON_PAGE = 30;
const ALL = '/api/v1/notifications';

/** What the address asks for. Anything else in it counts as nothing. */
export interface Wanted {
  show: 'unread' | 'all' | 'pinned';
  kind: 'all' | 'issue' | 'pull' | 'repository';
  /** `owner/name`, or nothing for all. */
  repo: string;
  page: number;
}

const oneOf = <T extends string>(all: readonly T[], word: string | null) =>
  all.find((one) => one === word) ?? all[0]!;

export function wantedIn(search: string): Wanted {
  const query = new URLSearchParams(search);
  const repo = query.get('repo') ?? '';
  return {
    show: oneOf(['unread', 'all', 'pinned'] as const, query.get('show')),
    kind: oneOf(['all', 'issue', 'pull', 'repository'] as const, query.get('kind')),
    repo: /^[^/]+\/[^/]+$/.test(repo) ? repo : '',
    page: Math.min(1_000_000, Math.max(1, Math.trunc(Number(query.get('page'))) || 1)),
  };
}

const placeOf = ({ repo }: Wanted) =>
  repo ? `/api/v1/repos/${repo.split('/').map(encodeURIComponent).join('/')}/notifications` : ALL;

export function listPath(wanted: Wanted): string {
  const query = new URLSearchParams({ limit: String(ON_PAGE), page: String(wanted.page) });
  if (wanted.show === 'all') query.set('all', 'true');
  if (wanted.show === 'pinned') query.set('status-types', 'pinned');
  if (wanted.kind !== 'all') query.set('subject-type', wanted.kind);
  return `${placeOf(wanted)}?${query}`;
}

/** It stays when the page is left, so that coming back shows it at once, with what was read since. */
const [listing, setListing] = createSignal<Listing>();
/** The number on the bell that goes with the list. More than that is something new. */
const [seen, setSeen] = createSignal(Infinity);
export { listing, seen };

let last = 0;

/** Loads a list and shows it. Of two questions only the later one counts. */
export async function load(path: string): Promise<void> {
  const mine = (last += 1);
  const { value, response } = await askWhole(
    path,
    {},
    { read: (json) => json as Notice[], mine: true },
  ).catch((error: unknown) => {
    // Somebody else is signed in, and the list was not theirs.
    if (error instanceof ApiError && error.kind === 'account') setListing(undefined);
    throw error;
  });
  if (mine !== last) return;
  const date = response.headers.get('Date');
  setSeen(Infinity);
  setListing((before) => ({
    path,
    items: share(before?.items, value),
    total: Number(response.headers.get('X-Total-Count') ?? value.length),
    // Whole seconds, rounded down: what came in the same second stays unread rather than unseen.
    at: date ? new Date(date).toISOString() : value[0]?.updated_at,
  }));
  const count = await askUnread();
  if (mine === last) setSeen(count);
}

/** Marks one. Reading keeps a pin, and taking a pin away keeps what is unread. */
export async function mark(notice: Notice, to: Partial<Pick<Notice, 'unread' | 'pinned'>>) {
  const { unread, pinned } = { ...notice, ...to };
  // The server unpins with `read`, reads with `pinned`, and leaves the pin alone with `unread`.
  const steps: string[] = [];
  if (pinned !== notice.pinned || !unread) steps.push(pinned ? 'pinned' : 'read');
  if (unread) steps.push('unread');
  try {
    for (const step of steps) {
      await change('PATCH', `${ALL}/threads/${notice.id}?to-status=${step}`, undefined, {
        forget: [],
      });
    }
    update(notice.id, { unread, pinned });
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 404) throw error;
    update(notice.id, { gone: true, unread: false });
  } finally {
    await askUnread();
  }
}

const update = (id: number, now: Partial<Notice>) => {
  const was = listing()?.items.find((one) => one.id === id);
  if (was) setSeen((count) => count + Number(now.unread ?? was.unread) - Number(was.unread));
  setListing(
    (list) =>
      list && {
        ...list,
        items: list.items.map((one) => (one.id === id ? { ...one, ...now } : one)),
      },
  );
};

/** Marks everything that the filters let through, up to the time when the list was written. */
export async function markAll(wanted: Wanted, { path, at }: Listing) {
  const query = new URLSearchParams();
  if (at) query.set('last_read_at', at);
  if (wanted.kind !== 'all') query.set('subject-type', wanted.kind);
  await change('PUT', `${placeOf(wanted)}?${query}`, undefined, { forget: [] });
  await load(path);
}
