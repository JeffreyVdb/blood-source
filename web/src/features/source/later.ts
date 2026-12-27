import { useLater } from '../../api/patient';
import { BASE } from '../../api/page';
import type { CommitLine, Point, Repo, Tree } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';

interface Place {
  repo: Repo;
  point: Point;
  path?: string;
  link?: string;
}

/** Below `/api/blood-source/v1/repos`: the patient form of a question that a page left open. */
const about = (what: string, { repo, point, path, link }: Place) =>
  `${BASE}/repos${repoAddress(repo)}/${what}?ref=${point.commit}&path=${link ? link.replace(/&/g, '%26') : encodeURIComponent(path ?? '')}`;

/**
 * Asks for what took too long to be in the page: the last commit of each entry, and how many
 * commits there are. The page is complete without them and speaks of neither, so if they don't
 * come it says nothing, and another visit asks again.
 */
export function useTreeLater(
  page: () => Pick<Tree, 'last_commits'> & Place & { commits?: number | null },
) {
  useLater(() => (page().last_commits === null ? about('last-commits', page()) : undefined));
  useLater(() => {
    const { commits, repo, point } = page();
    return commits === null
      ? `${BASE}/repos${repoAddress(repo)}/commit-count?commit=${point.commit}`
      : undefined;
  });
}

/** The same for the last commit of one file. */
export const useLastCommitLater = (page: () => Place & { last: CommitLine | null }) =>
  useLater(() => (page().last === null ? about('last-commits', page()) : undefined));

/** The same for who wrote the lines of a file. */
export const useBlameLater = (page: () => Place & { blame: object | null }) =>
  useLater(() => (page().blame === null ? about('blame-file', page()) : undefined));
