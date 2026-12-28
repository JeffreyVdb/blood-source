import type { CommitLine, OfRepo } from './shapes';
import type { Image } from './shapes-source';

/** How the address of a page ends is its `link`: percent signs are in it already. */
export interface WikiTitle {
  title: string;
  link: string;
}

export interface WikiListed extends WikiTitle {
  /** Who changed it last. Null when looking for it took too long. */
  last: CommitLine | null;
}

export interface WikiShown extends WikiTitle {
  /** Its text, for whoever changes it. */
  sha: string;
  size: number;
  /** Null if it is too large to be shown, or no text. */
  html: string | null;
  last: CommitLine | null;
}

export type WikiPast = CommitLine & { link: string };

/** Every address below `/{owner}/{repo}/wiki` has this answer. */
export interface WikiData extends OfRepo {
  page: 'wiki';
  view: 'page' | 'pages' | 'history' | 'edit' | 'new' | 'file' | 'missing' | 'empty';
  /** What the address asks for, as a title. */
  name: string;
  may_write: boolean;
  clone_http: string;
  clone_ssh: string;
  /** Set if this is an earlier version: its commit. */
  at?: string;
  shown?: WikiShown;
  /** What there is to change. It is missing if that is too large for here, or no text. */
  text?: string;
  history?: { commits: WikiPast[]; next: number | null; complete: boolean };
  list?: WikiListed[];
  /** The first pages by name, and how many there are. */
  titles: WikiTitle[];
  total: number;
  sidebar?: string;
  footer?: string;
  images?: Image[];
  /** How the address of the file ends, behind `/wiki/raw/`. */
  file?: string;
}

/** The section `wiki` of the settings of a repository. */
export interface WikiSettingsData extends OfRepo {
  wiki: {
    on: boolean;
    /** Where it is, if not here. */
    address: string;
    /** Whether everybody who is signed in and may read it may write it. */
    open: boolean;
    /** The branch with its pages, if somebody has written any. */
    branch: string | null;
    deleted: DeletedWiki[];
  };
}

export interface DeletedWiki {
  id: number;
  deleted_at: string;
  purge_after: string;
}
