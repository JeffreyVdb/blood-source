/** The answers about people, organisations and exploring. docs/WEB.md has the promise. */

import type { OfRepo } from './shapes';
import type { Machines, Shelf } from './shapes-actions';
import type { HooksView } from './shapes-hooks';
import type { LabelCount } from './shapes-issues';

export type AccountKind = 'person' | 'agent' | 'organisation';
/** `member` gives nothing by itself: only teams do. */
export type Role = 'owner' | 'writer' | 'reader' | 'member';

/** One page of a list. `page` counts from 1. */
export interface ListOf<T> {
  items: T[];
  total: number;
  page: number;
  more: boolean;
}

export interface RepoLine {
  owner: string;
  name: string;
  description: string;
  private: boolean;
  archived: boolean;
  empty: boolean;
  pushed_at: string | null;
}

export type RepoSort = 'pushed' | 'name' | 'newest';

export interface OrganisationLine {
  name: string;
  full_name: string;
  private: boolean;
  role: Role;
}

export interface Change {
  kind: 'branch' | 'tag' | 'ref';
  name: string;
  what: 'created' | 'deleted' | 'forced' | 'updated';
  commit: string | null;
}

export interface Push {
  id: number;
  owner: string;
  name: string;
  private: boolean;
  /** Null when the account is gone. */
  account: string | null;
  full_name: string;
  agent: boolean;
  at: string;
  /** The first few. `total` says how many there are. */
  changes: Change[];
  total: number;
}

/** `/` for somebody who is not signed in. */
export interface FrontData {
  page: 'front';
  host: string;
  repositories: RepoLine[];
  total: number;
}

/** `/` for somebody who is. */
export interface StartData {
  page: 'start';
  q: string;
  repositories: ListOf<RepoLine>;
  organisations: OrganisationLine[];
  more_organisations: boolean;
  pushes: Push[];
  /** For administrators only. */
  server: { version: string; commit: string; ready: boolean; schema: number | null } | null;
}

export interface AccountLine {
  name: string;
  full_name: string;
  kind: AccountKind;
  description: string;
  private: boolean;
  /** Whose agent it is. */
  agent_of: string | null;
  /** Only administrators are told. */
  disabled: boolean;
  created_at: string;
}

interface Explored {
  page: 'explore';
  q: string;
  sort: string;
  show: string;
}
export interface RepositoriesData extends Explored {
  section: 'repos';
  /** `q` is a topic, and only repositories with it are here. */
  topic: boolean;
  repositories: ListOf<RepoLine>;
}
export interface AccountsData extends Explored {
  section: 'users' | 'organizations';
  accounts: ListOf<AccountLine>;
}
export type ExploreData = RepositoriesData | AccountsData;

export interface Account extends AccountLine {
  website: string;
  location: string;
}

/** What whoever asks may do with an account, for showing. The server decides again. */
export interface May {
  own: boolean;
  role: Role | null;
  /** Whether everybody sees that they are a member. */
  public: boolean;
  create: boolean;
  settings: boolean;
}

export interface Member {
  name: string;
  full_name: string;
  agent: boolean;
  role: Role;
  public: boolean;
  since: string;
}

export interface Activity {
  /** Dates such as `2026-03-01`. Both days belong to it. */
  from: string;
  to: string;
  year: number | null;
  /** Only days with commits, the oldest first. */
  days: { date: string; commits: number }[];
  total: number;
  longest_streak: { days: number; from: string; to: string } | null;
  years: number[];
}

export interface DayOfWork {
  day: string;
  total: number;
  more: boolean;
  repositories: { owner: string; name: string; private: boolean; commits: number }[];
}

export interface AccountData {
  page: 'account';
  account: Account;
  may: May;
  q: string;
  sort: RepoSort;
  /** Which repositories: their own, those with a star of theirs, or on one's own page those one watches. */
  tab: '' | 'stars' | 'watching';
  repositories: ListOf<RepoLine>;
  organisations: OrganisationLine[];
  /** For an organisation. */
  members: ListOf<Member> | null;
  /** Null for an organisation: the page asks for it afterwards. */
  activity: Activity | null;
}

/** Who gave a repository a star, or watches everything in it. */
export interface FollowersData extends OfRepo {
  page: 'stars' | 'watchers';
  accounts: ListOf<AccountLine>;
}

export interface NewRepositoryData {
  page: 'new-repository';
  owners: { name: string; full_name: string; kind: AccountKind }[];
  owner: string;
}

/** Making a repository from a template, which is `repo`. */
export interface FromTemplateData extends OfRepo {
  page: 'from-template';
  owners: NewRepositoryData['owners'];
  owner: string;
  /** What of it one may take: `administered` is what only its administrators see. */
  may: { files: boolean; labels: boolean; administered: boolean };
  /** What comes from it can't be public. */
  only_private: boolean;
}

export interface DeletedRepository {
  id: number;
  name: string;
  description: string;
  private: boolean;
  deleted_at: string | null;
  purge_after: string | null;
}

export type Level = 'none' | 'read' | 'write';
export type Rights = Record<
  'code' | 'issues' | 'merge_requests' | 'projects' | 'actions' | 'releases' | 'wiki' | 'packages',
  Level
>;

export interface Team {
  /** The number that the API has for it. */
  id: number;
  name: string;
  description: string;
  all_repositories: boolean;
  rights: Rights;
  members: number;
  repositories: number;
}

export interface TeamRepository {
  owner: string;
  name: string;
  private: boolean;
}

/** All teams, or one with what belongs to it, or neither for the form of a new one. */
export interface TeamsView {
  most: number;
  list: Team[] | null;
  one: Team | null;
  members: ListOf<Member> | null;
  /** Null if the team has all of them. */
  repositories: ListOf<TeamRepository> | null;
}

export interface OrganisationSettingsData {
  page: 'organisation-settings';
  /** `hooks` is only the first of those in features/hooks/sections.ts. */
  section:
    | 'profile'
    | 'members'
    | 'teams'
    | 'team-new'
    | 'team'
    | 'labels'
    | 'secrets'
    | 'runners'
    | 'hooks'
    | 'hook-new'
    | 'hook'
    | 'hook-delivery'
    | 'deleted'
    | 'danger';
  account: Account;
  may: May;
  members: ListOf<Member> | null;
  teams: TeamsView | null;
  labels: LabelCount[] | null;
  hooks: HooksView | null;
  shelf: Shelf | null;
  machines: Machines | null;
  deleted: DeletedRepository[] | null;
  /** How many keep the organisation from being deleted, and how many of those are deleted. */
  repositories: number;
  deleted_repositories: number;
}
