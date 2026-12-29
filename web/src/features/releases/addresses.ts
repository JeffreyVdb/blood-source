import type { Repo } from '../../api/shapes';
import { encodePath, repoAddress } from '../../app/addresses';

/** Where releases are. The addresses are those of both other servers: docs/COMPATIBILITY.md. */

export const releasesAddress = (repo: Repo) => `${repoAddress(repo)}/releases`;
export const releaseAddress = (repo: Repo, tag: string) =>
  `${releasesAddress(repo)}/tag/${encodePath(tag)}`;
export const editAddress = (repo: Repo, tag: string) =>
  `${releasesAddress(repo)}/edit/${encodePath(tag)}`;
export const assetAddress = (repo: Repo, tag: string, name: string) =>
  `${releasesAddress(repo)}/download/${encodePath(tag)}/${encodeURIComponent(name)}`;
