import { createContext, useContext } from 'solid-js';
import type { Point, Repo } from '../api/shapes';

export interface RepoContextValue {
  /** The repository that the page belongs to. Nothing outside one, and before it is known. */
  repo: () => Repo | undefined;
  /** The branch, tag or commit of the page, if it is about one. */
  point: () => Point | undefined;
  /** Opens the search for a file by its path. */
  findFile: () => void;
}

export const RepoContext = createContext<RepoContextValue>({
  repo: () => undefined,
  point: () => undefined,
  findFile: () => {},
});

/** The repository around a page. Its own data comes from `usePage`. */
export const useRepo = () => useContext(RepoContext);
