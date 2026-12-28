import type { CommitRow, Diff, Piece } from './shapes-history';
import type {
  AllIssuesData,
  IssueFilter,
  IssueLine,
  Links,
  SpentTime,
  Text,
  TimelineData,
} from './shapes-issues';
import type { Offer, OfRepo, Someone } from './shapes';
import type { Held } from './shapes-actions';

/** What the server says about merge requests. docs/WEB.md has the promise. */

export type CheckState = 'success' | 'warning' | 'pending' | 'failure';

export interface MergeHead {
  branch: string;
  /** Null if the repository is gone, or whoever asks may not see it. */
  owner: string | null;
  repository: string | null;
  commit: string;
  /** The branch was deleted. */
  gone: boolean;
  /** Why it does not follow the branch, by the code of the error, or empty. */
  paused: string;
}

/** A merge request in a list. */
export interface MergeLine extends IssueLine {
  base: string;
  head: MergeHead;
  /** Empty without checks. */
  checks: CheckState | '';
  checks_passed: number;
  checks_total: number;
  review: 'approved' | 'changes' | 'waiting' | '';
  approvals: number;
  conflict: boolean;
}

/** `/{owner}/{repo}/pulls` */
export interface MergesData extends OfRepo {
  page: 'merge-requests';
  may: { open: boolean; manage: boolean };
  filter: IssueFilter;
  /** Whose review is asked for. */
  asked: Someone | null;
  open: number;
  closed: number;
  list: { items: MergeLine[]; total: number; page: number; more: boolean };
}

/** `/pulls`: those of all repositories that have to do with whoever asks. */
export interface AllMergesData extends Omit<AllIssuesData, 'list'> {
  page: 'all-merge-requests';
  list: MergesData['list'];
}

/** Some of those that wait, and how many there are. */
export interface Waiting<T extends IssueLine> {
  total: number;
  items: T[];
}

/** `/user/waiting`. One merge request can be in several of these. */
export interface WaitingData {
  page: 'waiting';
  /** For them, or for an organisation where they can create repositories. */
  offers: Offer[];
  /** Others want their review. */
  reviews: Waiting<MergeLine>;
  /** Their own, with a review that asks for changes. */
  changes: Waiting<MergeLine>;
  /** Their own, with a check that failed. */
  checks: Waiting<MergeLine>;
  /** Assigned to them. */
  merges: Waiting<MergeLine>;
  issues: Waiting<IssueLine>;
}

/** A repository that a merge request can come from or go to. */
export interface Place {
  owner: string;
  repository: string;
  default_branch: string;
}

/** `/{owner}/{repo}/pulls/new?base=&head=` */
export interface NewMergeData extends OfRepo {
  page: 'new-merge-request';
  may: { open: boolean; manage: boolean };
  from: Place[];
  into: Place[];
  base: string;
  /** As it is in the address: `branch`, or `owner/name:branch` of a fork. */
  head: string;
  head_owner: string;
  head_repository: string;
  head_branch: string;
  /** Why there can be no merge request, by the code of the error, or empty. */
  problem: string;
  /** The branch is private, and whoever asks can agree that its commits are shown here. */
  needs_sharing: boolean;
  /** The number of one that is open for the same two branches. */
  existing: number | null;
  ahead: number;
  behind: number;
  commits: CommitRow[];
  more: boolean;
  title: string;
  body: string;
  maintainers_may_edit: boolean;
  diff: Diff | null;
}

export interface Merge extends IssueLine {
  /** The title in pieces, if some of them lead to another tracker. */
  title_parts?: Piece[];
  base: string;
  base_tip: string | null;
  head: MergeHead;
  merge_base: string;
  merged: { at: string; by: Someone; method: string; commit: string | null } | null;
  /** Somebody is merging it at this moment. */
  merging: boolean;
  commits: number;
  behind: number;
}

export interface MayWithMerge {
  comment: boolean;
  react: boolean;
  change: boolean;
  manage: boolean;
  review: boolean;
  /** Approve, or ask for changes. */
  judge: boolean;
  merge: boolean;
  cancel: boolean;
}

export type Side = 'old' | 'new';

/** A comment at a line. Accounts are names, and null for those that are gone. */
export interface Said {
  id: number;
  review: number;
  author: string | null;
  body: string;
  html: string;
  version: number;
  created_at: string;
  edited_at: string | null;
  deleted: boolean;
  pending: boolean;
  can_edit: boolean;
  can_delete: boolean;
  can_restore: boolean;
  reactions: { content: string; accounts: string[] }[];
}

/** A conversation at some lines. */
export interface Talk {
  id: number;
  path: string;
  side: Side;
  first: number;
  last: number;
  commit: string;
  base_commit: string;
  /** The lines as they were, as Git writes a hunk. */
  hunk: string;
  /** Where they are now, or null if they changed. */
  now: { path: string; first: number; last: number } | null;
  outdated: boolean;
  resolved: boolean;
  resolved_by: string | null;
  resolved_at: string | null;
  can_resolve: boolean;
  /** It belongs to a review that was not sent. Only its author gets it. */
  pending: boolean;
  comments: Said[];
}

export type Verdict = 'comment' | 'approve' | 'changes';

export interface Review {
  id: number;
  author: string | null;
  state: Verdict | 'pending';
  body: string;
  html: string;
  version: number;
  commit: string;
  /** The branch has got new commits since. */
  stale: boolean;
  comments: number;
  submitted_at: string | null;
  edited_at: string | null;
  dismissed_at: string | null;
  dismissed_by: string | null;
  dismiss_reason: string;
}

export interface Talks {
  base: string;
  head: string;
  version: number;
  reviews: Review[];
  conversations: Talk[];
  pending_review: Review | null;
}

export type Method = 'merge' | 'rebase' | 'rebase-merge' | 'squash' | 'fast-forward-only';

export interface Obstacle {
  kind:
    | 'not-allowed'
    | 'approvals'
    | 'changes'
    | 'reviews'
    | 'behind'
    | 'checks'
    | 'files'
    | 'dependencies'
    | 'signatures'
    | 'too-many-commits';
  has: number;
  needs: number;
  /** Of checks or files, or one of the commits. */
  names: string[];
}

export interface Check {
  context: string;
  state: string;
  description: string;
  url: string;
  at: string;
}

export interface Merging {
  /** `unknown` if nobody has looked yet. */
  fit: 'clean' | 'conflict' | 'nothing' | 'unknown';
  conflicts: string[];
  obstacles: Obstacle[];
  by_force: boolean;
  /** The first one is what the repository prefers. */
  ways: { method: Method; title: string; message: string }[];
  by_hand: boolean;
  /** Who wants it to merge by itself. */
  asked: { by: Someone; method: string; at: string } | null;
  deletes_branch: boolean;
  may_update: boolean;
  may_rebase: boolean;
  update: 'merge' | 'rebase';
  may_delete_branch: boolean;
  may_restore_branch: boolean;
  /** It can go with the merge. */
  may_delete_after: boolean;
  /** Null if the branch is not of a fork. */
  maintainers_may_edit: boolean | null;
  may_let_maintainers: boolean;
  /** Agree that the commits of a private repository are shown here, or take that back. */
  may_share_head: boolean;
  may_unshare_head: boolean;
}

export interface Reviewer {
  person: Someone;
  state: 'waiting' | 'approved' | 'changes';
  stale: boolean;
}

interface OfMerge extends OfRepo {
  merge: Merge;
}

/** `/{owner}/{repo}/pulls/{number}` */
export interface MergeData extends OfMerge {
  page: 'merge-request';
  text: Text;
  closed: { at: string; by: Someone } | null;
  locked: string | null;
  may: MayWithMerge;
  timeline: TimelineData;
  talks: Talks;
  /** Everybody whom `talks` names. */
  people: Someone[];
  reviewers: Reviewer[];
  links: Links | null;
  time: SpentTime | null;
  checks: { state: CheckState | ''; items: Check[] };
  /** Runs from outside that wait for an approval. Only for those who may give it. */
  held: Held | null;
  merging: Merging;
}

/** `/{owner}/{repo}/pulls/{number}/commits` */
export interface MergeCommitsData extends OfMerge {
  page: 'merge-request-commits';
  commits: CommitRow[];
  more: boolean;
  complete: boolean;
}

/** `/{owner}/{repo}/pulls/{number}/files` */
export interface MergeFilesData extends OfMerge {
  page: 'merge-request-files';
  may: MayWithMerge;
  talks: Talks;
  people: Someone[];
  ignores_space: boolean;
  diff: Diff | null;
}
