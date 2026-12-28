import * as t from '#texts/actions-words';
import type { Attempt, JobLine, Result, RunLine, RunState } from '../../api/shapes-actions';
import type { StateName } from '../../design/Icon';

/** How a state looks, and what it is called. `wait` is the sign for what has not begun. */
export interface Look {
  sign: StateName | 'wait';
  word: string;
}

const RESULTS: Record<Result, Look> = {
  success: { sign: 'passed', word: t.passed },
  failure: { sign: 'failed', word: t.failed },
  cancelled: { sign: 'skipped', word: t.cancelled },
  skipped: { sign: 'skipped', word: t.skipped },
};

const isResult = (word: string): word is Result => Object.hasOwn(RESULTS, word);

export function lookOf(of: { state: RunState | 'done'; result: string | null }): Look {
  if (of.state === 'running') return { sign: 'running', word: t.running };
  if (of.state !== 'done') return { sign: 'wait', word: t.waiting };
  // A job without a result has not ended well, and nothing else is known of it.
  return RESULTS[of.result && isResult(of.result) ? of.result : 'failure'];
}

export const lookOfRun = (run: RunLine): Look =>
  run.held ? { sign: 'wait', word: t.needsApproval } : lookOf(run);

export function lookOfJob(job: JobLine): Look {
  if (job.ending) return { sign: 'running', word: t.stopping };
  if (job.forgiven && job.result === 'failure') return { sign: 'skipped', word: t.failedAllowed };
  return lookOf(job);
}

export const lookOfAttempt = (one: Attempt): Look =>
  lookOf({
    state: one.finished_at ? 'done' : one.started_at ? 'running' : 'waiting',
    result: one.result,
  });

const EVENTS: Record<string, string> = {
  push: t.eventPush,
  pull_request: t.eventMerge,
  pull_request_target: t.eventMergeBase,
  pull_request_review: t.eventReview,
  issues: t.eventIssue,
  issue_comment: t.eventComment,
  schedule: t.eventSchedule,
  workflow_dispatch: t.eventHand,
  workflow_run: t.eventRun,
  repository_dispatch: t.eventProgram,
  create: t.eventCreate,
  delete: t.eventDelete,
  release: t.eventRelease,
};

/** What a run was caused by. An event that has no words yet keeps the name that workflows know. */
export const eventInWords = (event: string) =>
  Object.hasOwn(EVENTS, event) ? EVENTS[event]! : event;

const REASONS: Record<string, string> = {
  lost: t.reasonLost,
  'too-long': t.reasonTooLong,
  'no-runner': t.reasonNoRunner,
  replaced: t.reasonReplaced,
  'not-approved': t.reasonNotApproved,
  'fail-fast': t.reasonFailFast,
  'needs-failed': t.reasonNeeds,
  'switched-off': t.reasonOff,
};

/** Why a job ended so. Anything but these is a sentence of the server already. */
export const reasonInWords = (reason: string) =>
  Object.hasOwn(REASONS, reason) ? REASONS[reason]! : reason;

const [SECOND, MINUTE, HOUR] = [1000, 60_000, 3_600_000];

/** '4 s', '1 min 5 s', '2 h 10 min'. */
export function lengthInWords(ms: number): string {
  if (!(ms >= SECOND)) return t.underASecond;
  const seconds = Math.floor(ms / SECOND);
  if (ms < MINUTE) return t.seconds({ seconds });
  const minutes = Math.floor(ms / MINUTE);
  if (ms < HOUR) return t.minutes({ minutes, seconds: seconds % 60 });
  return t.hours({ hours: Math.floor(ms / HOUR), minutes: minutes % 60 });
}

/** How long something took, or takes so far. Nothing before it began. */
export function tookInWords(
  of: { started_at: string | null; finished_at: string | null },
  now: number,
): string | undefined {
  if (!of.started_at) return undefined;
  const end = of.finished_at ? Date.parse(of.finished_at) : now;
  return lengthInWords(Math.max(0, end - Date.parse(of.started_at)));
}
