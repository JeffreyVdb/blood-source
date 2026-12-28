import type { OfRepo, Someone } from './shapes';

/** What the server says about issues, labels and milestones. docs/WEB.md has the promise. */

export interface LabelLine {
  id: number;
  name: string;
  /** Six hexadecimal digits, without a #. */
  color: string;
  description: string;
  /** Only one label with the same words before its last `/` can be on an issue. */
  exclusive: boolean;
  archived: boolean;
  /** It belongs to the organisation, not to the repository. */
  shared: boolean;
}

export interface MilestoneLine {
  id: number;
  title: string;
  open: number;
  closed: number;
  due_at: string | null;
  closed_at: string | null;
}

export type CloseReason = 'done' | 'not-planned' | 'duplicate';
export type LockReason = 'resolved' | 'spam' | 'too heated' | 'off-topic';

export interface IssueLine {
  owner: string;
  repository: string;
  number: number;
  /** It is a merge request. They share their numbers with issues. */
  merge: boolean;
  draft: boolean;
  title: string;
  state: 'open' | 'closed' | 'merged';
  reason: CloseReason | null;
  author: Someone;
  created_at: string;
  updated_at: string;
  closed_at: string | null;
  due_at: string | null;
  comments: number;
  labels: LabelLine[];
  assignees: Someone[];
  milestone: MilestoneLine | null;
}

export interface IssueList {
  items: IssueLine[];
  total: number;
  /** Counted from 1. */
  page: number;
  more: boolean;
}

/** `/issues` */
export interface AllIssuesData {
  type: string;
  q: string;
  state: string;
  sort: string;
  open: number;
  closed: number;
  list: IssueList;
}

/** What is asked for in the address, with the names of what it means. */
export interface IssueFilter {
  q: string;
  state: string;
  sort: string;
  labels: LabelLine[];
  milestone: MilestoneLine | null;
  author: Someone | null;
  assignee: Someone | null;
  mentions: Someone | null;
  /** What an issue must not have: `labels=0` and the like. */
  without: ('labels' | 'milestone' | 'assignee')[];
  /** Names in the address that nothing here has. */
  unknown: string[];
}

/** `/{owner}/{repo}/issues` */
export interface IssuesData extends OfRepo {
  may: { open: boolean; manage: boolean; admin: boolean };
  filter: IssueFilter;
  open: number;
  closed: number;
  list: IssueList;
  pinned: IssueLine[];
  /** How many were deleted and can come back. Only for those who may bring them back. */
  deleted: number;
}

/** `/{owner}/{repo}/issues/deleted` */
export interface DeletedIssuesData extends OfRepo {
  items: {
    number: number;
    title: string;
    author: Someone;
    deleted_at: string;
    purge_after: string;
  }[];
  total: number;
  number: number;
  more: boolean;
}

export interface Reaction {
  content: string;
  count: number;
  /** Whoever asks is one of them. */
  mine: boolean;
  names: string[];
}

/** A file that somebody attached to a text. */
export interface Attached {
  id: number;
  uuid: string;
  name: string;
  size: number;
  uploader: string;
  at: string;
  /** Its address is not in the text, so it is shown below. */
  listed: boolean;
  /** These three only for pictures: `PNG`, and how large it is. */
  format: string | null;
  width: number | null;
  height: number | null;
}

/** A text that people write in Markdown. */
export interface Text {
  html: string;
  /** What was typed. Only for those who may change it. */
  body: string | null;
  /** Grows with each change. Whoever sends one says which version they had before them. */
  version: number;
  edited_at: string | null;
  reactions: Reaction[];
  /** Those of texts in reviews are not said: they are in the text itself. */
  files?: Attached[];
}

/** Something that happened to an issue or merge request: a comment, or a line. */
export interface TimelineEntry {
  id: number;
  kind: string;
  at: string;
  actor: Someone;
  /** What belongs to the kind: docs/ISSUES-AND-MERGE-REQUESTS.md has them all. */
  detail: Record<string, unknown>;
  text?: Text;
  /** Who was assigned, or asked for a review. */
  person?: Someone;
  /** The issue or merge request in which this one is mentioned. */
  issue?: {
    owner: string;
    repository: string;
    number: number;
    merge: boolean;
    title: string;
    state: IssueLine['state'];
  };
  commit?: { id: string; owner: string; repository: string };
}

export interface TimelineData {
  /** Of all entries, also those in parts that did not come. */
  total: number;
  /** How many a part has. */
  size: number;
  /** Counted from 1, in their order. The first and the last are always there. */
  parts: { part: number; items: TimelineEntry[] }[];
}

/** The time that people spent on one. All lengths are in seconds. */
export interface SpentTime {
  /** Whether whoever asks may write down time. */
  may: boolean;
  total: number;
  /** 0 for none. */
  estimate: number;
  /** Whoever spent most comes first. */
  shares: { person: Someone; seconds: number }[];
  /** The last 50, the newest first. */
  entries: { id: number; person: Someone; seconds: number; at: string; may_remove: boolean }[];
  /** One's own, wherever it runs. `elsewhere` is nothing if that is here. `began` says which one is meant. */
  stopwatch: { started_at: string; began: number; elsewhere: IssueLine | null } | null;
}

/** What this one waits for, and what waits for it. Only what whoever asks may read. */
export interface Links {
  waits_for: IssueLine[];
  blocks: IssueLine[];
}

/** `/{owner}/{repo}/issues/{number}` */
export interface IssueData extends OfRepo {
  /** Nothing if the repository does without dependencies. */
  links: Links | null;
  /** Nothing if the repository does not write down time. */
  time: SpentTime | null;
  issue: IssueLine;
  text: Text;
  closed: { at: string; by: Someone; reason: CloseReason | null } | null;
  locked: LockReason | '' | null;
  pinned: boolean;
  timeline: TimelineData;
  may: { comment: boolean; react: boolean; change: boolean; manage: boolean; delete: boolean };
}

export interface TemplateField {
  id: string;
  kind: 'markdown' | 'textarea' | 'input' | 'dropdown' | 'checkboxes';
  label: string;
  /** The text itself, or what stands above the field. */
  html: string;
  placeholder: string;
  value: string;
  /** The answer is code in this language. */
  code: string | null;
  multiple: boolean;
  options: { label: string; html: string; required: boolean }[];
  required: boolean;
  number: boolean;
  regex: string | null;
}

export interface Template {
  file: string;
  name: string;
  about: string;
  title: string;
  ref: string;
  labels: { id: number; name: string; color: string }[];
  /** The text to begin with, when it has no fields. */
  content: string;
  fields: TemplateField[];
}

/** `/{owner}/{repo}/issues/new` */
export interface NewIssueData extends OfRepo {
  may: { open: boolean; manage: boolean; admin: boolean };
  templates: {
    issues: Template[];
    /** Whether an issue may begin without a template. */
    blank: boolean;
    links: { name: string; url: string; about: string }[];
    /** Files with mistakes. Only for those who can repair them. */
    broken: { file: string; line: number; what: string }[];
  };
  given: { labels: LabelLine[]; milestone: MilestoneLine | null; assignees: Someone[] };
}

export interface LabelCount {
  label: LabelLine;
  /** Issues and merge requests that are open and have it. */
  open: number;
}

/** `/{owner}/{repo}/labels` */
export interface LabelsData extends OfRepo {
  may: { open: boolean; manage: boolean; admin: boolean };
  labels: LabelCount[];
  /** Those of the organisation. */
  shared: LabelCount[];
  owner: string;
}

export interface MilestoneItem extends MilestoneLine {
  description: string;
  html: string;
  updated_at: string;
}

/** `/{owner}/{repo}/milestones` */
export interface MilestonesData extends OfRepo {
  may: { open: boolean; manage: boolean; admin: boolean };
  q: string;
  state: string;
  open: number;
  closed: number;
  list: { items: MilestoneItem[]; total: number; page: number; more: boolean };
}

/** What an issue can get, and by whom it can be: for the pickers. */
export interface IssueChoices {
  labels: LabelLine[];
  milestones: MilestoneLine[];
  /** Those who opened one here. */
  authors: Someone[];
  /** Those who have one. */
  assignees: Someone[];
  /** Those who can get one. Only for those who may give it to them. */
  writers: Someone[];
}
