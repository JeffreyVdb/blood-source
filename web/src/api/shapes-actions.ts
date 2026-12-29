import type { OfRepo, Repo, Someone } from './shapes';
import type { Diff } from './shapes-history';

/** What the server says about Actions: `server/src/web/page/actions.blood` and `shelves.blood`. */

export type RunState = 'blocked' | 'waiting' | 'running' | 'done';
export type Result = 'success' | 'failure' | 'cancelled' | 'skipped';

/** One run of a workflow, for lists and at the head of its pages. */
export interface RunLine {
  /** For the addresses of Forgejo's API. People see `number`. */
  id: number;
  number: number;
  title: string;
  /** The name of the workflow, and its file. */
  workflow: string;
  path: string;
  event: string;
  action: string;
  commit: string;
  branch: string | null;
  tag: string | null;
  /** The issue or merge request that it is about. */
  issue: number | null;
  by: Someone | null;
  /** It comes from somebody who may not write here. */
  outside: boolean;
  /** It waits for approval. */
  held: boolean;
  state: RunState;
  result: Result | null;
  attempt: number;
  /** Why the workflow could not be used, in words of the server. */
  mistake: string;
  approved_by: Someone | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

/** Why something waits. `places` are jobs of the run, `runs` numbers of others. */
export interface Wait {
  why:
    | 'approval'
    | 'run-group'
    | 'needs'
    | 'group'
    | 'matrix'
    | 'no-runner'
    | 'no-labels'
    | 'no-outside'
    | 'paused'
    | 'offline'
    | 'turn'
    | 'soon';
  places: number[];
  runs: number[];
  labels: string[];
}

export interface JobLine {
  id: number;
  /** Its number in the run, as in its address. */
  place: number;
  name: string;
  needs: number[];
  /** The job that calls the workflow in which this one is. */
  parent: number | null;
  calls: boolean;
  labels: string[];
  state: RunState;
  result: Result | null;
  /** It failed, and the workflow lets it. */
  forgiven: boolean;
  /** `too-long`, `lost` and others that the server knows, or nothing. */
  reason: string;
  /** Somebody cancelled it, and its machine is still at it. */
  ending: boolean;
  wait: Wait | null;
  runner: string | null;
  /** It is from an earlier attempt, and did not run again. */
  kept: boolean;
  started_at: string | null;
  finished_at: string | null;
}

export interface Attempt {
  attempt: number;
  result: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface Remark {
  place: number;
  step: number;
  level: 'failure' | 'warning' | 'notice';
  title: string;
  message: string;
  path: string;
  line: number | null;
}

/** What whoever asks may do: with runs and workflows, with runs from outside, with settings. */
export interface MayAct {
  change: boolean;
  decide: boolean;
  admin: boolean;
}

/** `/{owner}/{repo}/actions` where they are off, for whoever can switch them on. */
interface ActionsOff extends OfRepo {
  page: 'actions';
  on: false;
}

export interface ActionsOn extends OfRepo {
  page: 'actions';
  on: true;
  may: MayAct;
  asked: { workflow: string; branch: string; event: string; state: string; by: string };
  /** Whom the address asks for, and there is no such account. */
  nobody: boolean;
  workflows: { path: string; name: string }[];
  /** What the newest runs have, to choose from. */
  branches: string[];
  events: string[];
  people: Someone[];
  runs: RunLine[];
  total: number;
  at: number;
  size: number;
  /** How many runs wait for approval. */
  unapproved: number;
  /** Whether there is a runner at all. */
  runners: boolean;
}

export type ActionsData = ActionsOff | ActionsOn;

export interface Schedule {
  rule: string;
  zone: string;
  /** Null while it is paused, or the workflow is off. */
  next_at: string | null;
  last_at: string | null;
}

export interface Workflow {
  path: string;
  name: string;
  mistake: string;
  on: boolean;
  gone: boolean;
  by_hand: boolean;
  schedules: Schedule[];
}

/** `/{owner}/{repo}/actions/workflows` */
export interface WorkflowsData extends OfRepo {
  page: 'workflows';
  may: MayAct;
  workflows: Workflow[];
}

interface OfRun extends OfRepo {
  may: MayAct;
  run: RunLine;
  /** The one on the screen, which `?attempt=` chooses. */
  attempt: number;
  wait: Wait | null;
  jobs: JobLine[];
  remarks: Remark[];
  log_days: number;
}

export interface Artifact {
  id: number;
  name: string;
  size: number;
  created_at: string;
  expires_at: string;
  gone: boolean;
}

/** `/{owner}/{repo}/actions/runs/{number}` */
export interface RunData extends OfRun {
  page: 'run';
  /** All attempts, the present one too. */
  attempts: Attempt[];
  summaries: { place: number; html: string }[];
  artifacts: Artifact[];
  more_artifacts: boolean;
  /** What a run that waits for approval changes in the files of workflows. */
  touched: { paths: string[]; more: number; diff: Diff | null; hidden: Hidden[] } | null;
}

export interface Step {
  number: number;
  name: string;
  state: 'waiting' | 'running' | 'done';
  result: Result | null;
  started_at: string | null;
  finished_at: string | null;
  /** Its first line in the log, from 0. */
  first: number | null;
  lines: number;
}

/** `/{owner}/{repo}/actions/runs/{number}/jobs/{place}` */
export interface JobData extends OfRun {
  page: 'job';
  place: number;
  steps: Step[];
  summary: string;
  log: { job: number; lines: number | null; gone_at: string | null };
}

/** A file whose change is not in the diff, and why. */
export interface Hidden {
  path: string;
  why: 'many' | 'slow' | 'busy' | 'large' | 'unknown';
}

/** What a workflow asks for before it starts. */
export interface StartForm {
  path: string;
  ref: string;
  inputs: {
    name: string;
    description: string;
    required: boolean;
    default: string;
    type: 'string' | 'boolean' | 'choice' | 'number' | 'environment';
    options: string[];
  }[];
}

/** Runs from outside that wait, on the page of their merge request. */
export interface Held {
  runs: RunLine[];
  /** The files of workflows that it changes. Null if the server could not say. */
  paths: string[] | null;
  /** So many more are not in `paths`. */
  more: number;
  /** The server could not say it for one of the runs from outside. */
  unknown: boolean;
}

// Settings

export interface Shelf {
  secrets: { name: string; description: string; updated_at: string; set: boolean }[];
  variables: { name: string; value: string; description: string; updated_at: string }[];
  more: boolean;
}

/** Last report from a runner. Storage and memory are in MiB, quota in thousandths of a CPU. */
export interface RunnerResources {
  slots: number;
  cpus: number | null;
  busy_percent: number | null;
  memory: number | null;
  available: number | null;
  disk: number | null;
  disk_used: number | null;
  quota: number | null;
  memory_limit: number | null;
  memory_current: number | null;
}

export interface Machine {
  resources: RunnerResources | null;
  sampled_at: string | null;
  id: number;
  home: 'server' | 'account' | 'repository';
  name: string;
  description: string;
  state: 'waiting' | 'approved' | 'refused';
  is_paused: boolean;
  takes_outside: boolean;
  is_online: boolean;
  labels: string[];
  system: string;
  processor: string;
  version: string;
  address: string;
  tailnet_name: string;
  created_at: string;
  approved_at: string | null;
  approver: string | null;
  last_seen_at: string | null;
  jobs: number;
  /** Whose jobs it takes, or null for everybody's. */
  serves: string | null;
  /** It belongs to the place whose settings these are. */
  own: boolean;
}

export interface Machines {
  list: Machine[];
  more: boolean;
  site: string | null;
  has_release_key: boolean;
  targets: string[];
  version: string;
}

export interface Queue {
  items: {
    owner: string;
    repository: string;
    run: number;
    place: number;
    name: string;
    labels: string[];
    since: string;
  }[];
  total: number;
}

/** Whose settings an answer is about: those of a repository, an organisation, a person or the server. */
export type SettingsOf =
  | { page: 'settings'; repo: Repo }
  | { page: 'organisation-settings'; account: { name: string } }
  | { page: 'account-settings' }
  | { page: 'admin' };

export type SecretsData = { shelf: Shelf } & SettingsOf;

/** `queue` is only in the administration. */
export type RunnersData = { machines: Machines; queue?: Queue } & SettingsOf;

/** `/{owner}/{repo}/settings/actions` */
export interface ActionsSettingsData extends OfRepo {
  artifact_storage: {
    mode: 'default' | 'local' | 's3';
    default_mode: 'local' | 's3';
    retained: { endpoint: string; region: string; bucket: string }[];
    endpoint: string;
    region: string;
    bucket: string;
  };
  on: boolean;
  /** People whose runs need no approval. */
  trusted: Someone[];
  artifact_days: number;
  log_days: number;
}
