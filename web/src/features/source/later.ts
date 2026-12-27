import { createEffect } from 'solid-js';
import { getJson } from '../../api/client';
import { BASE, fetchPage, forget, pageAddress } from '../../api/page';
import type { Tree } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';

/** What was asked for already, by commit and path. Once is enough, whatever the answer. */
const asked = new Set<string>();

/**
 * Asks for what took too long to be in the page: the last commit of each entry, and how many
 * commits there are. The server keeps what it finds, so the page is then asked for once more.
 */
export function useLater(page: () => Tree & { path?: string; commits?: number | null }) {
  createEffect(page, ({ repo, point, path = '', last_commits, commits }) => {
    const questions: string[] = [];
    if (last_commits === null)
      questions.push(`last-commits?ref=${point.commit}&path=${encodeURIComponent(path)}`);
    if (commits === null) questions.push(`commit-count?commit=${point.commit}`);
    for (const question of questions) {
      const address = `${repoAddress(repo)}/${question}`;
      if (asked.has(address)) continue;
      asked.add(address);
      const here = pageAddress(window.location.pathname, window.location.search);
      void getJson(`${BASE}/repos${address}`, { read: () => undefined, timeout: 60_000 }).then(
        () => forget(here).then(() => fetchPage(here)),
        // The page is complete without it. Another visit asks again.
        () => asked.delete(address),
      );
    }
  });
}
