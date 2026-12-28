import type { OfRepo, Someone } from './shapes';

/** The answers about releases. docs/WEB.md has the promise. */

export interface Asset {
  id: number;
  uuid: string;
  name: string;
  size: number;
  downloads: number;
  at: string;
}

/** Where the tag of a release is. `moved` and `gone`: a push did that after it was published. */
export type TagState = 'there' | 'moved' | 'gone' | 'to-make';

export interface Release {
  id: number;
  tag: string;
  /** Its title, or else its tag. */
  name: string;
  /** Its notes. */
  html: string;
  /** Only those who may write see one. */
  draft: boolean;
  prerelease: boolean;
  /** Whether it does without the files that the server packs from its commit. */
  hide_archives: boolean;
  author: Someone;
  /** When it was published, or for a draft when somebody last wrote it. */
  at: string;
  tag_state: TagState;
  /** What the tag leads to, if it is a commit. */
  commit: string | null;
  assets: Asset[];
  /** How many files that the notes name were gone when the tag was made at last. 0 for whoever cannot write. */
  lost_files: number;
}

export interface ReleasesData extends OfRepo {
  page: 'releases';
  items: Release[];
  number: number;
  size: number;
  total: number;
  /** The one that counts as the latest, wherever it is in the list. */
  latest: number | null;
  may_write: boolean;
}

export interface ReleaseData extends OfRepo {
  page: 'release';
  release: Release;
  is_latest: boolean;
  may_write: boolean;
}

export interface WriteReleaseData extends OfRepo {
  page: 'new-release' | 'edit-release';
  release: {
    /** 0 for one that is not there yet. */
    id: number;
    tag: string;
    target: string;
    tag_message: string;
    title: string;
    body: string;
    draft: boolean;
    prerelease: boolean;
    hide_archives: boolean;
    version: number;
    tag_state: TagState;
  };
  assets: Asset[];
  /** The first of those that can come back, the last one that was deleted first. */
  deleted_assets: Asset[];
  /** How many can come back. */
  deleted_total: number;
  /** Bytes that one file can have, and how many files there can be. */
  file_most: number;
  files_most: number;
}

export interface DeletedReleasesData extends OfRepo {
  page: 'deleted-releases';
  items: {
    id: number;
    tag: string;
    name: string;
    draft: boolean;
    deleted_at: string;
    purge_after: string;
  }[];
  number: number;
  size: number;
  total: number;
}
