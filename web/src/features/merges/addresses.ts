import type { Repo } from '../../api/shapes';
import type { MergeHead, Side } from '../../api/shapes-merges';
import { encodePath, repoAddress } from '../../app/addresses';
import type { Place } from '../diff/place';

type Named = Pick<Repo, 'owner' | 'name'>;

export const mergesAddress = (repo: Named) => `${repoAddress(repo)}/pulls`;
export const mergeAddress = (repo: Named, number: number) => `${mergesAddress(repo)}/${number}`;

/** A branch as an address and people name it: with its repository only if that is another one. */
export function headName(repo: Named, { owner, repository, branch }: MergeHead): string {
  if (!owner || !repository || (owner === repo.owner && repository === repo.name)) return branch;
  return repository === repo.name ? `${owner}:${branch}` : `${owner}/${repository}:${branch}`;
}

/** The branch itself, or undefined if it is gone or hidden. */
export function headAddress({ owner, repository, branch, gone }: MergeHead): string | undefined {
  if (!owner || !repository || gone) return undefined;
  return `${repoAddress({ owner, name: repository })}/src/branch/${encodePath(branch)}`;
}

/** Where a new merge request begins. Without a name the server takes the default branch. */
export function newMergeAddress(repo: Named, names: { base?: string; head?: string } = {}) {
  const query = new URLSearchParams();
  if (names.base) query.set('base', names.base);
  if (names.head) query.set('head', names.head);
  const text = query.toString();
  return `${mergesAddress(repo)}/new${text && `?${text}`}`;
}

/** The lines of a diff are named by letters, and the server names the sides. */
export const letterOf = (side: Side): 'L' | 'R' => (side === 'old' ? 'L' : 'R');
export const sideOf = (letter: Place['side']): Side => (letter === 'L' ? 'old' : 'new');
