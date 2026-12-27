import { change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import { accountAddress, repoAddress } from '../../app/addresses';

/** The address of a repository in the API of Forgejo. */
export const repoApi = (repo: Repo) => `/api/v1/repos${repoAddress(repo)}`;

/** Changes something about a repository, and forgets the pages that may show it. */
export const changeRepo = (repo: Repo, body: object) =>
  change('PATCH', repoApi(repo), body, {
    forget: [accountAddress(repo.owner), '/explore', '/user/settings', '/admin'],
  });

/** For a change after which the page has another address. */
export const changeAndMove = (repo: Repo, body: object) =>
  change('PATCH', repoApi(repo), body, { forget: [] });

export const isOwner = (repo: Repo) => repo.permission === 'owner';
