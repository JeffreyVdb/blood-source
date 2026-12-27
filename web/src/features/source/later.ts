import { createEffect } from 'solid-js';
import { getJson } from '../../api/client';
import { BASE, fetchPage, forget, pageAddress } from '../../api/page';
import type { CommitLine, Point, Repo, Tree } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';

/** What was asked for already, by commit and path. Once is enough, whatever the answer. */
const asked = new Set<string>();

/** Below `/api/blood-source/v1/repos`: the patient form of a question that a page left open. */
function askPatiently(address: string) {
  if (asked.has(address)) return;
  asked.add(address);
  const here = pageAddress(window.location.pathname, window.location.search);
  void getJson(`${BASE}/repos${address}`, { read: () => undefined, timeout: 60_000 }).then(
    () => forget(here).then(() => fetchPage(here)),
    // The page is complete without it. Another visit asks again.
    () => asked.delete(address),
  );
}

const about = (point: Point, place: { path?: string; link?: string }) =>
  `ref=${point.commit}&path=${place.link ? place.link.replace(/&/g, '%26') : encodeURIComponent(place.path ?? '')}`;

/**
 * Asks for what took too long to be in the page: the last commit of each entry, and how many
 * commits there are. The server keeps what it finds, so the page is then asked for once more.
 */
export function useLater(
  page: () => Pick<Tree, 'repo' | 'point' | 'last_commits'> & {
    path?: string;
    link?: string;
    commits?: number | null;
  },
) {
  createEffect(page, (now) => {
    const home = repoAddress(now.repo);
    if (now.last_commits === null) askPatiently(`${home}/last-commits?${about(now.point, now)}`);
    if (now.commits === null) askPatiently(`${home}/commit-count?commit=${now.point.commit}`);
  });
}

/** The same for the last commit of one file. */
export function useLastCommitLater(
  page: () => { repo: Repo; point: Point; path: string; link?: string; last: CommitLine | null },
) {
  createEffect(page, (now) => {
    if (now.last === null)
      askPatiently(`${repoAddress(now.repo)}/last-commits?${about(now.point, now)}`);
  });
}

/** The same for who wrote the lines of a file. */
export function useBlameLater(
  page: () => { repo: Repo; point: Point; path: string; link?: string; blame: object | null },
) {
  createEffect(page, (now) => {
    if (now.blame === null)
      askPatiently(`${repoAddress(now.repo)}/blame-file?${about(now.point, now)}`);
  });
}
