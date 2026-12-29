import type { Offer, OfRepo } from './shapes';

/** What the server says about the pages of settings and administration. docs/WEB.md has them. */

/** Every section of the settings of a repository. */
interface OfSettings extends OfRepo {
  page: 'settings';
  /** The names of those that this person may see. */
  sections: string[];
}

export interface GeneralData extends OfSettings {
  section: 'general';
  facts: {
    size: number;
    created_at: string;
    /** When Git last packed new objects together, and when it last packed everything. */
    packed_at: string | null;
    packed_all_at: string | null;
    /** When that last failed, if it has not worked since. */
    failed_at: string | null;
  };
  /** The first fifty, and whether there are more. */
  branches: { names: string[]; more: boolean };
}

export type Role = 'read' | 'write' | 'admin';

export interface Collaborator {
  name: string;
  full_name: string;
  agent: boolean;
  permission: Role;
}

export interface CollaboratorsData extends OfSettings {
  section: 'people';
  collaborators: Collaborator[];
}

export interface DangerData extends OfSettings {
  section: 'danger';
  /** Who gets the repository at once. Everybody else has to accept it. Empty for those who may not give it away. */
  receivers: { name: string; organisation: boolean }[];
  /** It waits until somebody accepts it. */
  offer: Offer | null;
}

export type RepositorySettings = GeneralData | CollaboratorsData | DangerData;

interface OfAccount {
  page: 'account-settings';
}

export interface ProfileData extends OfAccount {
  section: 'profile';
  name: string;
  full_name: string;
  description: string;
  website: string;
  location: string;
}

export interface Email {
  id: number;
  address: string;
  main: boolean;
  confirmed_at: string | null;
  added_at: string;
}

export interface EmailsData extends OfAccount {
  section: 'emails';
  name: string;
  emails: Email[];
  most: number;
  /** What the button of the identity provider says, if there is one. */
  provider: string | null;
  /** Whether they may confirm addresses, also their own. */
  admin: boolean;
}

export interface Identity {
  issuer: string;
  subject: string;
  connected_at: string;
  last_used_at: string | null;
}

export interface Session {
  id: number;
  user_agent: string;
  address: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  current: boolean;
}

export interface WaysInData extends OfAccount {
  section: 'sign-in';
  password: boolean;
  provider: string | null;
  identities: Identity[];
  sessions: Session[];
}

export interface Token {
  id: number;
  name: string;
  last_eight: string;
  scopes: string[];
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
  /** `owner/name` of each it is limited to. Null for no limit. */
  repositories: string[] | null;
}

export interface Key {
  id: number;
  title: string;
  kind: string;
  fingerprint: string;
  created_at: string;
  last_used_at: string | null;
}

export interface TokensData extends OfAccount {
  section: 'tokens';
  name: string;
  tokens: Token[];
}

export interface KeysData extends OfAccount {
  section: 'keys';
  name: string;
  keys: Key[];
}

export interface Agent {
  name: string;
  full_name: string;
  description: string;
  disabled: boolean;
  created_at: string;
}

export interface AgentsData extends OfAccount {
  section: 'agents';
  agents: Agent[];
  most: number;
}

export interface AgentData extends OfAccount {
  section: 'agent';
  agent: Agent;
  tokens: Token[];
  keys: Key[];
}

export interface DeletedRepository {
  id: number;
  owner: string;
  name: string;
  private: boolean;
  size: number;
  deleted_at: string | null;
  purge_after: string | null;
}

export interface DeletedData extends OfAccount {
  section: 'deleted';
  repositories: DeletedRepository[];
}

export type AccountSettings =
  | ProfileData
  | (OfAccount & { section: 'appearance' })
  | EmailsData
  | WaysInData
  | TokensData
  | KeysData
  | AgentsData
  | AgentData
  | DeletedData;

interface OfSite {
  page: 'admin';
}

/** A page of a list: `at` counts from 1, and `size` is the most on a page. */
interface Listed extends OfSite {
  total: number;
  at: number;
  size: number;
}

export interface PersonLine {
  name: string;
  full_name: string;
  agent: boolean;
  admin: boolean;
  disabled: boolean;
  created_at: string;
}

export interface PeopleData extends Listed {
  section: 'people';
  q: string;
  state: '' | 'administrators' | 'disabled' | 'agents';
  people: PersonLine[];
}

export interface PersonData extends OfSite {
  section: 'person';
  /** Whether it is the administrator who looks. */
  me: boolean;
  person: PersonLine;
  /** Whose agent it is. */
  belongs_to: string | null;
  emails: Email[];
  agents: string[];
  repositories: number;
}

export interface Invited {
  id: number;
  email: string | null;
  is_admin: boolean;
  created_by: string | null;
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  accepted_at: string | null;
  accepted_by: string | null;
}

export interface InvitationsData extends Listed {
  section: 'invitations';
  invitations: Invited[];
}

export interface RepositoriesData extends Listed {
  section: 'repositories';
  q: string;
  deleted: boolean;
  repositories: (DeletedRepository & { archived: boolean; pushed_at: string | null })[];
}

export interface Trouble {
  owner: string;
  name: string;
  reason: string;
  at: string;
  failures: number;
}

/** Something that the server does again and again, or that an administrator can start. */
export interface Schedule {
  kind: string;
  /** `@every 1h`, or five fields as in cron, in UTC. `null` if only people start it. */
  rule: string | null;
  next_at: string | null;
  last_finished_at: string | null;
  last_result: 'done' | 'failed' | null;
  last_error: string | null;
  /** Of its task, if there is one now. */
  state: TaskState | null;
}

export type TaskState = 'waiting' | 'running' | 'failed';

export interface Task {
  id: number;
  kind: string;
  state: TaskState;
  due_at: string;
  /** It runs, and somebody asked for it once more. */
  runs_again: boolean;
  /** Tries so far, with the one that is under way. */
  attempts: number;
  /** Of the last try that did not work. */
  last_error: string | null;
  started_at: string | null;
  failed_at: string | null;
}

/** The repository that a task is about, and the merge request, if it is about one. */
export interface TaskPlace {
  task: number;
  owner: string;
  name: string;
  number: number | null;
}

export interface TasksData extends Listed {
  section: 'tasks';
  state: '' | TaskState;
  schedules: Schedule[];
  /** Failed ones first, then those that run, then by when they are due. */
  tasks: Task[];
  places: TaskPlace[];
  /** Of all tasks, whatever `state` says. */
  counts: Record<TaskState, number>;
  worker: Worker;
}

/** The process that does what takes long, such as packing. */
export interface Worker {
  /** A service of its own, started by the server, or not there. */
  whose: 'service' | 'server' | 'none';
  version: string | null;
  since: string | null;
  doing: {
    kind: string;
    since: string;
    /** `null` if it was deleted meanwhile. */
    repository: { owner: string; name: string } | null;
  } | null;
  waiting: number;
}

export interface ServerData extends OfSite {
  section: 'server';
  status: { version: string; commit: string; ready: boolean; schema: number };
  public_url: string | null;
  provider: string | null;
  counts: {
    people: number;
    agents: number;
    organisations: number;
    disabled: number;
    repositories: number;
    deleted: number;
    /** Of all repositories, and of the database. */
    bytes: number;
    database_bytes: number;
  };
  /** Repositories that could not be looked after, and those whose commits could not be counted. */
  maintenance: Trouble[];
  counting: Trouble[];
  cache: {
    entries: number;
    bytes: number;
    limit: number;
    hits: number;
    misses: number;
    dropped: number;
  };
}

export type Administration =
  PeopleData | PersonData | InvitationsData | RepositoriesData | TasksData | ServerData;

/** Whether each part is on, under the names with which the API changes them. */
export interface Switches {
  has_code: boolean;
  /** Also when they are in another tracker. */
  has_issues: boolean;
  has_pull_requests: boolean;
  /** The board. */
  has_projects: boolean;
  has_releases: boolean;
  has_wiki: boolean;
  has_actions: boolean;
}

/** `/{owner}/{repo}/settings/issues` */
export interface PartsData extends OfRepo {
  section: 'issues';
  /** As they are saved. `repo.has` says what is left of it while code or issues are off. */
  switches: Switches;
  dependencies: boolean;
  /** Whether time is written down, and whether only by writers. */
  time: boolean;
  time_by_writers: boolean;
  /** The other tracker that has the issues, with the words of the API for its style. */
  tracker: {
    url: string;
    format: string;
    style: 'numeric' | 'alphanumeric' | 'regexp';
    pattern: string;
  } | null;
}

export type MergeMethod = 'merge' | 'rebase' | 'rebase-merge' | 'squash' | 'fast-forward-only';

/** `/{owner}/{repo}/settings/merging`, with the names under which the API changes them. */
export interface MergingData extends OfRepo {
  section: 'merging';
  merging: {
    allow_merge_commits: boolean;
    allow_rebase: boolean;
    allow_rebase_explicit: boolean;
    allow_squash_merge: boolean;
    allow_fast_forward_only_merge: boolean;
    allow_manual_merge: boolean;
    autodetect_manual_merge: boolean;
    allow_rebase_update: boolean;
    default_merge_style: MergeMethod;
    default_update_style: 'merge' | 'rebase';
    default_delete_branch_after_merge: boolean;
    default_allow_maintainer_edit: boolean;
    ignore_whitespace_conflicts: boolean;
  };
}

/** A file of Git LFS that a repository has. */
export interface LargeFile {
  sha256: string;
  size: number;
  came_by: 'upload' | 'fork' | 'merge';
  added_at: string;
  /** Null while something in Git points to it. */
  unused_since: string | null;
  /** The first places in the default branch or elsewhere, and how many there are. */
  paths: string[];
  places: number;
}

export interface FileLock {
  id: number;
  path: string;
  owner: string;
  locked_at: string;
}
export interface Locks {
  locks: FileLock[];
  /** Asks for the rest as `after`. */
  next: number | null;
}

export type FileKind = 'images' | 'design' | 'video' | 'audio' | 'documents' | 'archives';

/** How the default branch says which files go into Git LFS. */
export interface LargeSetup {
  branch: string;
  kinds: { name: FileKind; patterns: string[]; on: boolean; ordinary: number; bytes: number }[];
  others: string[];
  left_out: boolean;
  /** What clones leave out instead, because somebody chose it in `.lfsconfig`. */
  own_left_out: string | null;
  may_push: boolean;
  empty: boolean;
}

/** `/{owner}/{repo}/settings/large-files`. docs/LARGE-FILES.md says what all this is. */
export interface LargeFilesData extends OfRepo {
  section: 'large-files';
  large_files: {
    on: boolean;
    incomplete: boolean;
    most_in_commit: number | null;
    count: number;
    bytes: number;
    unused: number;
    unused_bytes: number;
    /** The last time that somebody asked for the unused ones to go. */
    removal: {
      clock_ahead: boolean;
      message: string | null;
      looking: boolean;
      failed: boolean;
      ended_at: string | null;
      count: number;
      bytes: number;
    } | null;
    files: LargeFile[];
  };
  locks: Locks;
  /** What the last look at all versions found. */
  history: {
    looking: boolean;
    failed: boolean;
    ended_at: string | null;
    files: number;
    bytes: number;
    largest: { id: string; size: number; path: string | null }[];
  };
  setup: LargeSetup;
}

/** What a rule says about a branch, or about all whose names fit a pattern. */
export interface BranchRule {
  id: number;
  rule_name: string;
  enable_push: boolean;
  enable_push_whitelist: boolean;
  push_whitelist_usernames: string[];
  push_whitelist_teams: string[];
  push_whitelist_deploy_keys: boolean;
  enable_force_push: boolean;
  enable_force_push_allowlist: boolean;
  force_push_allowlist_usernames: string[];
  force_push_allowlist_teams: string[];
  force_push_allowlist_deploy_keys: boolean;
  enable_deletion: boolean;
  enable_deletion_allowlist: boolean;
  deletion_allowlist_usernames: string[];
  deletion_allowlist_teams: string[];
  enable_merge_whitelist: boolean;
  merge_whitelist_usernames: string[];
  merge_whitelist_teams: string[];
  enable_bypass_allowlist: boolean;
  bypass_allowlist_usernames: string[];
  bypass_allowlist_teams: string[];
  enable_approvals_whitelist: boolean;
  approvals_whitelist_username: string[];
  approvals_whitelist_teams: string[];
  required_approvals: number;
  enable_status_check: boolean;
  status_check_contexts: string[];
  block_on_rejected_reviews: boolean;
  block_on_official_review_requests: boolean;
  block_on_outdated_branch: boolean;
  dismiss_stale_approvals: boolean;
  ignore_stale_approvals: boolean;
  ignore_pusher_approvals: boolean;
  require_signed_commits: boolean;
  protected_file_patterns: string;
  unprotected_file_patterns: string;
  apply_to_admins: boolean;
}

/** `/{owner}/{repo}/settings/branches`. */
export interface BranchesData extends OfRepo {
  section: 'branches';
  rules: BranchRule[];
  /** Names of checks that reported lately. */
  checks: string[];
}

/** Who may touch tags of a name, or all that fit a pattern. */
export interface TagRule {
  id: number;
  name_pattern: string;
  whitelist_usernames: string[];
  whitelist_teams: string[];
}

/** `/{owner}/{repo}/settings/tags`. */
export interface TagsData extends OfRepo {
  section: 'tags';
  rules: TagRule[];
}

/** An SSH key that opens one repository. */
export interface DeployKey extends Key {
  can_write: boolean;
  is_active: boolean;
  /** `maker` if whoever answers for it may not administer the repository any more. */
  off_because: 'maker' | null;
  maker: string | null;
}

/** `/{owner}/{repo}/settings/keys`. */
export interface DeployKeysData extends OfRepo {
  section: 'keys';
  keys: DeployKey[];
}
