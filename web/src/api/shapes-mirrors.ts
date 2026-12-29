import type { AccountKind } from './shapes-people';
import type { Repo } from './shapes';

/** What the server says about mirrors. docs/MIRRORS.md explains each field. */

export interface HostKey {
  key: string;
  kind: string;
  fingerprint: string;
}

export interface Mirror {
  id: number;
  direction: 'pull' | 'push';
  name: string;
  /** Never with a sign-in in it. */
  address: string;
  login: string;
  has_secret: boolean;
  /** For SSH: what the other server has to let in. */
  public_key: string;
  branch_filter: string;
  prune: boolean;
  on_push: boolean;
  /** It ends by itself after the first sync that brought everything. */
  is_once: boolean;
  /** Such as `8h0m0s`, and `0s` for never by itself. */
  interval: string;
  host_key: HostKey | null;
  /** Another key that the other server showed later. Nothing is sent or fetched until somebody confirms it. */
  offered_key: HostKey | null;
  is_active: boolean;
  /** `maker` if the server switched it off, because `maker` may not administer the repository any more. */
  off_because: 'maker' | null;
  maker: string | null;
  created_at: string;
  tried_at: string | null;
  synced_at: string | null;
  next_at: string | null;
  failures: number;
  /** After a sync without failures: what of it did not work. */
  last_error: string;
  state: '' | 'waiting' | 'running';
}

export interface MirrorsData {
  page: 'settings';
  repo: Repo;
  section: 'mirrors' | 'mirror-new' | 'mirror';
  mirrors: {
    /** Whether this server allows mirrors at all. */
    on: boolean;
    /** How many a repository can be pushed to. */
    most: number;
    /** The one that it follows first, then those it is pushed to. */
    list: Mirror[];
    /** The one of the address. Null below `pull` if the repository follows no other. */
    mirror: Mirror | null;
  };
}

/** `/repo/migrate`: a repository from an address. */
export interface ImportRepositoryData {
  page: 'import-repository';
  owners: { name: string; full_name: string; kind: AccountKind }[];
  owner: string;
  on: boolean;
}
