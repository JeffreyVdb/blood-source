import type { Point, PointKind, Repo } from '../api/shapes';

/** The addresses of the interface, made in one place. They are Forgejo's: docs/COMPATIBILITY.md. */

/** A path or a branch in an address: each part encoded, the slashes as they are. */
export function encodePath(path: string): string {
  return path.split('/').map(encodeURIComponent).join('/');
}

export function repoAddress(repo: Pick<Repo, 'owner' | 'name'>): string {
  return `/${encodeURIComponent(repo.owner)}/${encodeURIComponent(repo.name)}`;
}

/** The address of its picture, if it has one. */
export const repoPicture = (repo: Repo) =>
  repo.picture && `/repo-avatars${repoAddress(repo)}?v=${repo.picture}`;

/** The pages that show a place in the history, and the files as they are. */
export type View = 'src' | 'commits' | 'blame' | 'raw' | 'media';

export function pointAddress(
  repo: Repo,
  point: Pick<Point, 'kind' | 'name'>,
  path = '',
  view: View = 'src',
): string {
  const home = repoAddress(repo);
  const isHome = point.kind === 'branch' && point.name === repo.default_branch && !path;
  if (view === 'src' && isHome) return home;
  const below = path ? `/${encodePath(path)}` : '';
  return `${home}/${view}/${point.kind}/${encodePath(point.name)}${below}`;
}

/**
 * The same for a path that the server gave together with its `link`. Only a path that is not UTF-8
 * has one: the text of such a path is not enough to find it again.
 */
export function placeAddress(
  repo: Repo,
  point: Pick<Point, 'kind' | 'name'>,
  place: { path: string; link?: string },
  view: View = 'src',
): string {
  if (!place.link) return pointAddress(repo, point, place.path, view);
  return `${repoAddress(repo)}/${view}/${point.kind}/${encodePath(point.name)}/${place.link}`;
}

export function commitAddress(repo: Pick<Repo, 'owner' | 'name'>, id: string): string {
  return `${repoAddress(repo)}/commit/${id}`;
}

export function accountAddress(name: string): string {
  return `/${encodeURIComponent(name)}`;
}

/** Ids are 40 or 64 characters. People recognise them by the first ten. */
export const shortId = (id: string) => id.slice(0, 10);

/** What a branch, tag or commit is called on a button. */
export const pointName = (point: { kind: PointKind; name: string }) =>
  point.kind === 'commit' ? shortId(point.name) : point.name;
