import { BASE, change } from '../../api/page';
import { getJson } from '../../api/client';
import type { Repo } from '../../api/shapes';
import { encodePath, repoAddress } from '../../app/addresses';
import { shown } from '../../design/Name';
import type { Answer, Ask } from './log';

/** Where Actions are: the addresses of their pages, and those that the server is asked at. */

export type Named = Pick<Repo, 'owner' | 'name'>;

export const actionsAddress = (repo: Named) => `${repoAddress(repo)}/actions`;
export const workflowsAddress = (repo: Named) => `${actionsAddress(repo)}/workflows`;
export const runAddress = (repo: Named, number: number, attempt?: number) =>
  `${actionsAddress(repo)}/runs/${number}${attempt ? `?attempt=${attempt}` : ''}`;
/** `attempt` only for one that is not the last. */
export const jobAddress = (repo: Named, number: number, place: number, attempt?: number) =>
  `${runAddress(repo, number)}/jobs/${place}${attempt ? `?attempt=${attempt}` : ''}`;
/** The file of a workflow, in the default branch or as it was in a commit. */
export const fileAddress = (repo: Repo, path: string, commit?: string) =>
  `${repoAddress(repo)}/src/${commit ? `commit/${commit}` : `branch/${encodePath(repo.default_branch)}`}/${encodePath(path)}`;

/** `test.yml` of `.forgejo/workflows/test.yml`. */
export const fileName = (path: string) => path.slice(path.lastIndexOf('/') + 1);
/** What a workflow is called on the screen. The server gives the path of one that has no name of its own. */
export const flowName = (name: string, path: string) =>
  shown(name && name !== path ? name : fileName(path));

/** The API of Forgejo and Gitea, which counts runs by `id`. */
export const theirs = (repo: Named) => `/api/v1/repos${repoAddress(repo)}/actions`;
/** Our own, which counts them as people see them. */
export const ours = (repo: Named) => `${BASE}/repos${repoAddress(repo)}/actions`;

/** Changes something about runs, and asks again for what the screen shows of it. */
export const changeRuns = <T = undefined>(
  repo: Named,
  method: Parameters<typeof change>[0],
  path: string,
  body?: object,
  read?: (json: unknown) => T,
) => change(method, path, body, { forget: [repoAddress(repo)], read });

/** Longer than the server waits for new lines. */
const PATIENCE_MS = 40_000;

export const askLog =
  (repo: Named, job: number): Ask =>
  (query, signal) => {
    const words = new URLSearchParams(
      Object.entries(query).map(([name, value]) => [name, String(value)]),
    );
    return getJson(`${ours(repo)}/jobs/${job}/lines?${words}`, {
      read: (json) => json as Answer,
      timeout: PATIENCE_MS,
      signal,
    });
  };

/** Where the server looks for workflows first. */
export const FOLDER = '.forgejo/workflows';
export const EXAMPLE_FILE = `${FOLDER}/test.yml`;
