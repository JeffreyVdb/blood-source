import { ApiError, getJson } from '../../api/client';
import { BASE, change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';

/** The parts of the wiki that stand beside and below every page. */
export const SIDEBAR = '_Sidebar';
export const FOOTER = '_Footer';
/** What the first page is called. */
export const HOME = 'Home';

export type WikiAction = '_new' | '_edit' | '_revision' | '_pages';

/** `link` is how the server ends the address of a page. Without one it is the first page. */
export function wikiAddress(
  repo: Pick<Repo, 'owner' | 'name'>,
  link = '',
  query: { action?: WikiAction; rev?: string; skip?: number } = {},
): string {
  const words = Object.entries(query)
    .filter(([, value]) => value !== undefined && value !== 0)
    .map(([name, value]) => `${name}=${value}`)
    .join('&');
  return `${repoAddress(repo)}/wiki${link && `/${link}`}${words && `?${words}`}`;
}

const forgejo = (repo: Repo) => `/api/v1/repos${repoAddress(repo)}/wiki`;
const below = (repo: Repo) => ({ forget: [wikiAddress(repo)] });

export interface Saved {
  title: string;
  sub_url: string;
  sha: string;
}
interface Words {
  title: string;
  text: string;
  message: string;
}
const body = ({ title, text, message }: Words) => ({
  title,
  content_base64: toBase64(text),
  message,
});
const readSaved = (json: unknown) => json as Saved;

export const createPage = (repo: Repo, words: Words) =>
  change('POST', `${forgejo(repo)}/new`, body(words), { ...below(repo), read: readSaved });

/** `sha` is the text that this changes. If the server has another one by now, it refuses. */
export const changePage = (repo: Repo, link: string, sha: string, words: Words) =>
  change(
    'PATCH',
    `${forgejo(repo)}/page/${link}`,
    { ...body(words), sha },
    { ...below(repo), read: readSaved },
  );

export const deletePage = (repo: Repo, link: string, sha: string) =>
  change('DELETE', `${forgejo(repo)}/page/${link}?sha=${sha}`, undefined, { forget: [] });

/** What the server has now, or undefined if the page is gone. */
export async function getPage(repo: Repo, link: string) {
  try {
    return await getJson(`${forgejo(repo)}/page/${link}`, {
      read: (json) => {
        const { sha, title, content_base64 } = json as Saved & { content_base64: string };
        return { sha, title, text: fromBase64(content_base64) };
      },
    });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return undefined;
    throw error;
  }
}

/** Markdown as it will look in the wiki, where links lead to its pages. */
export const renderPage = (repo: Repo, text: string) =>
  change(
    'POST',
    `${BASE}/repos${repoAddress(repo)}/wiki/rendered`,
    { text },
    { forget: [], read: (json) => (json as { html: string }).html },
  );

/** A call with all bytes at once has too many arguments for browsers. */
const PIECE = 8192;

export function toBase64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let all = '';
  for (let at = 0; at < bytes.length; at += PIECE)
    all += String.fromCharCode(...bytes.subarray(at, at + PIECE));
  return btoa(all);
}

export const fromBase64 = (text: string) =>
  new TextDecoder().decode(Uint8Array.from(atob(text), (letter) => letter.charCodeAt(0)));
