import { getJson } from '../../api/client';
import { BASE, change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { IssueChoices } from '../../api/shapes-issues';
import type { Talks } from '../../api/shapes-merges';
import { repoAddress } from '../../app/addresses';

/** Where the server is asked about issues, merge requests and what people write there. */

type Named = Pick<Repo, 'owner' | 'name'>;

/** The address of a repository in the API of Forgejo. */
export const forgejo = (repo: Named) => `/api/v1/repos${repoAddress(repo)}`;
/** The address of a repository in our own API. */
export const ours = (repo: Named) => `${BASE}/repos${repoAddress(repo)}`;

/**
 * A text that people write: that of an issue or merge request itself, or a comment. In a merge
 * request there are two more, which only our own API has.
 */
export interface TextPlace {
  repo: Repo;
  /** The text of the issue or merge request with this number… */
  number?: number;
  /** …or the comment with this id. */
  comment?: number;
  /** …or, in the merge request `number`, the comment at a line… */
  line?: number;
  /** …or what a review says as a whole. */
  review?: number;
}

/** Comments at lines and reviews have addresses below their merge request. */
const isInMerge = ({ line, review }: TextPlace) => line !== undefined || review !== undefined;

const below = ({ number, comment, line, review }: TextPlace) => {
  if (line !== undefined) return `/pulls/${number}/line-comments/${line}`;
  if (review !== undefined) return `/pulls/${number}/reviews/${review}`;
  return comment === undefined ? `/issues/${number}` : `/issues/comments/${comment}`;
};
export const oursOf = (place: TextPlace) => ours(place.repo) + below(place);
export const forgejoOf = (place: TextPlace) =>
  (isInMerge(place) ? ours : forgejo)(place.repo) + below(place);
/** A changed text, with the version that somebody had before them when they began. */
export const changedText = (place: TextPlace, body: string, version: number) =>
  isInMerge(place) ? { body, version } : { body, content_version: version };
/** Names a text for a draft. The id of a repository stays when its name changes. */
export const draftOf = (place: TextPlace) => `${place.repo.id}${below(place)}`;

/** Changes something in a repository, and asks again for what the screen shows of it. */
export const changeIn = (
  repo: Repo,
  method: Parameters<typeof change>[0],
  path: string,
  body?: object,
) => change(method, path, body, { forget: [repoAddress(repo), '/issues'] });

export interface Saved {
  title: string;
  body: string;
  version: number;
}

/** What the server has now, as it was typed. */
export function getText(place: TextPlace): Promise<Saved> {
  if (isInMerge(place)) return getTextInMerge(place);
  return getJson(oursOf(place), {
    read: (json) => {
      const { version, issue, comment } = json as {
        version: number;
        issue?: { title: string; body: string };
        comment?: { body: string };
      };
      const { title = '', body = '' } = { ...issue, ...comment };
      return { title, body, version };
    },
  });
}

async function getTextInMerge({ repo, number, line, review }: TextPlace): Promise<Saved> {
  const all = await getJson(`${ours(repo)}/pulls/${number}/conversations`, {
    read: (json) => json as Pick<Talks, 'reviews' | 'conversations'>,
  });
  const texts = line === undefined ? all.reviews : all.conversations.flatMap((one) => one.comments);
  const found = texts.find(({ id }) => id === (line ?? review));
  return { title: '', body: found?.body ?? '', version: found?.version ?? 0 };
}

export interface Revision {
  id: number;
  title: string;
  /** What the text was before this change. */
  body: string;
  edited_by: { login: string; full_name: string };
  edited_at: string;
}
export const getRevisions = (place: TextPlace): Promise<Revision[]> =>
  getJson(`${oursOf(place)}/revisions`, {
    read: (json) =>
      isInMerge(place)
        ? (json as RevisionInMerge[]).map((one, id) => ({
            id,
            title: '',
            body: one.body,
            edited_by: { login: one.edited_by ?? '', full_name: '' },
            edited_at: one.edited_at,
          }))
        : (json as Revision[]),
  });
type RevisionInMerge = { body: string; edited_by: string | null; edited_at: string };

/** Markdown as it will look. */
export const getRendered = (repo: Repo, text: string) =>
  change('POST', `${ours(repo)}/rendered`, { text }, { forget: [], read: readHtml });
const readHtml = (json: unknown) => (json as { html: string }).html;

export interface FoundIssue {
  number: number;
  title: string;
  merge: boolean;
  state: 'open' | 'closed' | 'merged';
}
export const findIssues = (repo: Repo, q: string, signal?: AbortSignal) =>
  getJson(`${ours(repo)}/find-issues?${new URLSearchParams({ q })}`, {
    read: (json) => (json as { issues: FoundIssue[] }).issues,
    signal,
  });

export interface FoundAccount {
  name: string;
  full_name: string;
  agent_of: string | null;
}
export const findAccounts = (q: string, signal?: AbortSignal) =>
  getJson(`${BASE}/find/accounts?${new URLSearchParams({ q })}`, {
    read: (json) => (json as { accounts: FoundAccount[] }).accounts,
    signal,
  });

/** Choices this old are asked for again. */
const FRESH_MS = 15_000;
const asked = new Map<string, { at: number; choices: Promise<IssueChoices> }>();

/** What an issue can get. Pointing at a button asks for it, so it is there when it opens. */
export function getChoices(repo: Repo, kind: 'issues' | 'pulls' = 'issues') {
  const path = `${ours(repo)}/issue-choices${kind === 'pulls' ? '?type=pulls' : ''}`;
  const known = asked.get(path);
  if (known && performance.now() - known.at < FRESH_MS) return known.choices;
  const choices = getJson(path, { read: (json) => json as IssueChoices });
  asked.set(path, { at: performance.now(), choices });
  // One that failed is asked for again at once.
  choices.catch(() => asked.delete(path));
  return choices;
}

/** After a label or a milestone has changed. */
export const forgetChoices = () => asked.clear();
