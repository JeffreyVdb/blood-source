/**
 * What the server says about a page: docs/WEB.md has the promise. These answers come with the
 * interface from the same binary, so their shape is trusted. Their contents are not: they are
 * what people pushed, and go into a page as text only.
 */

export interface Repo {
  id: number;
  owner: string;
  owner_kind: 'person' | 'agent' | 'organisation';
  name: string;
  description: string;
  website: string;
  private: boolean;
  archived: boolean;
  /** Others can be made from it. */
  template: boolean;
  /** Nothing was pushed yet. */
  empty: boolean;
  default_branch: string;
  object_format: 'sha1' | 'sha256';
  permission: 'read' | 'write' | 'admin' | 'owner';
  clone_http: string;
  clone_ssh: string;
  branches: number;
  tags: number;
  stars?: number;
  watchers?: number;
  /** Those that are published. */
  releases: number;
  may_write_releases: boolean;
  topics: string[];
  pushed_at: string | null;
  /** If it follows a repository on another server: then nobody can push to it. */
  mirror?: {
    /** When it was last in step. */
    synced_at: string | null;
    /** Only for those who administer it. */
    source: MirrorSource | null;
  };
  /** Which parts it has. There is no link to one that is switched off. */
  has: {
    /** False for whoever only has rights to other parts. */
    code: boolean;
    issues: boolean;
    merge_requests: boolean;
    board: boolean;
    releases: boolean;
    wiki: boolean;
    actions: boolean;
    /** Where the issues are, if they are in another tracker. */
    tracker: string | null;
  };
  /** Where its wiki is, if that is not here. */
  wiki_address?: string;
  /** The version of its picture, if it has one. */
  picture?: string;
  /** How many are open. */
  open: { issues: number; merge_requests: number };
}

/** Where a repository gets its branches and tags from, and how that goes. */
export interface MirrorSource {
  address: string;
  /** It ends by itself once everything is here. */
  once: boolean;
  active: boolean;
  state: '' | 'waiting' | 'running';
  tried_at: string | null;
  failures: number;
  problem: string;
  /** The other server showed another SSH key, which somebody has to confirm. */
  key_changed: boolean;
}

export type PointKind = 'branch' | 'tag' | 'commit';

/** Where in the history a page is. The name of a commit is its id. */
export interface Point {
  kind: PointKind;
  name: string;
  commit: string;
}

/** Somebody in a commit. `account` is whose address it is, if anybody's here. */
export interface Someone {
  name: string;
  account: string | null;
  agent: boolean;
  /** Avatar version when already resolved by the server (`""` if known to have none). */
  avatar?: string;
}

export interface CommitLine {
  id: string;
  subject: string;
  author: Someone;
  authored_at: string;
  committer: Someone;
  committed_at: string;
}

/** Lines of code. `marks[i]` is for `lines[i]`: start, length, class, start, length, class… */
export interface Code {
  lines: string[];
  marks: number[][];
}

export interface Entry {
  name: string;
  /** Only for a name that is not UTF-8: how its address is written, percent signs included. */
  link?: string;
  kind: 'dir' | 'file' | 'program' | 'link' | 'submodule';
  id: string;
  size?: number;
  /** A file of Git LFS, whose `size` is that of the file itself. `missing` if the server does not have it. */
  large?: 'here' | 'missing';
  /** Which of `last_commits` changed it last. */
  last?: number;
}

/** Every page of a repository has these. */
export interface OfRepo {
  repo: Repo;
}

export interface Tree extends OfRepo {
  point: Point;
  entries: Entry[];
  /** How many entries there are. More than `entries` has, when it was cut off. */
  total: number;
  /** The last commit that changed this directory. */
  last: CommitLine | null;
  /** Null when finding them took too long for the page. Then it asks for them afterwards. */
  last_commits: { complete: boolean; commits: CommitLine[] } | null;
}

export interface HomeData extends Tree {
  page: 'home';
  /** Null when counting took too long for the page. */
  commits: number | null;
}

export interface EmptyData extends OfRepo {
  page: 'empty';
}

/** For whoever may read some parts of the repository, but not its code. */
export interface WithoutCodeData extends OfRepo {
  page: 'without-code';
}

export interface DirData extends Tree {
  page: 'dir';
  path: string;
}

export interface FileData extends OfRepo {
  page: 'file';
  point: Point;
  path: string;
}

/** A repository that waits until its receiver accepts it. */
export interface Offer {
  id: number;
  repository_id: number;
  owner: string;
  name: string;
  private: boolean;
  sender: string;
  receiver: string;
  created_at: string;
  ends_at: string;
}
