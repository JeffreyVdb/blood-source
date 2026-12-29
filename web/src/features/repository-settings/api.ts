import { change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';

/** The address of a repository in the API of Forgejo. */
export const repoApi = (repo: Repo) => `/api/v1/repos${repoAddress(repo)}`;

/** Changes something about a repository. Every list of repositories may show it. */
export const changeRepo = (repo: Repo, body: object) =>
  change('PATCH', repoApi(repo), body, { forget: [''] });

/** For a change after which the page has another address. */
export const changeAndMove = (repo: Repo, body: object) =>
  change('PATCH', repoApi(repo), body, { forget: [] });

export const isOwner = (repo: Repo) => repo.permission === 'owner';

/** What Forgejo has no address for. */
export const ownRepoApi = (repo: Repo) => `/api/blood-source/v1/repos${repoAddress(repo)}`;

/** Where the parts of a repository are switched on and off. */
export const partsAddress = (repo: Repo) => `${repoAddress(repo)}/settings/issues`;
