import * as t from '#texts/hooks';
import { list } from '../../app/language';

/**
 * What a webhook can ask for, as people choose it. The server has the names in
 * server/src/hooks/events.blood, and a test compares the two.
 */
export interface EventKind {
  name: string;
  words: string;
  hint?: string;
  /** What somebody gets as well who asks for this one. */
  includes?: EventKind[];
}

const comments: EventKind = { name: 'pull_request_review_comment', words: t.eventReviewComment };

export const EVENTS: { words: string; events: EventKind[] }[] = [
  {
    words: t.groupRepository,
    events: [
      { name: 'push', words: t.eventPush, hint: t.eventPushHint },
      { name: 'create', words: t.eventCreate },
      { name: 'delete', words: t.eventDelete },
      { name: 'status', words: t.eventStatus, hint: t.eventStatusHint },
      { name: 'fork', words: t.eventFork },
      { name: 'repository', words: t.eventRepository, hint: t.eventRepositoryHint },
    ],
  },
  {
    words: t.groupIssues,
    events: [
      {
        name: 'issues',
        words: t.eventIssues,
        hint: t.eventIssuesHint,
        includes: [
          { name: 'issue_assign', words: t.eventIssueAssign },
          { name: 'issue_label', words: t.eventIssueLabel },
          { name: 'issue_milestone', words: t.eventIssueMilestone },
        ],
      },
      {
        name: 'issue_comment',
        words: t.eventComment,
        includes: [{ name: 'pull_request_comment', words: t.eventMergeComment }],
      },
    ],
  },
  {
    words: t.groupMerges,
    events: [
      {
        name: 'pull_request',
        words: t.eventMerge,
        hint: t.eventMergeHint,
        includes: [
          { name: 'pull_request_sync', words: t.eventMergeSync },
          { name: 'pull_request_review_request', words: t.eventReviewRequest },
          { name: 'pull_request_assign', words: t.eventMergeAssign },
          { name: 'pull_request_label', words: t.eventMergeLabel },
          { name: 'pull_request_milestone', words: t.eventMergeMilestone },
        ],
      },
      {
        name: 'pull_request_review',
        words: t.eventReview,
        includes: [
          { name: 'pull_request_review_approved', words: t.eventApproved },
          { name: 'pull_request_review_rejected', words: t.eventRejected },
          comments,
        ],
      },
    ],
  },
];

const tops = EVENTS.flatMap(({ events }) => events);
const all = tops.flatMap((event) => [event, ...(event.includes ?? [])]);

/** Asking for these brings everything. */
export const EVERYTHING = tops.map(({ name }) => name);

const kindOf = (name: string) => all.find((event) => event.name === name);

/** One event in words. One that has none here, such as that of a newer server, goes by its name. */
export const eventInWords = (name: string) => kindOf(name)?.words ?? name;

/** Whether `name` comes along with something else that was asked for. */
export const isIncluded = (wanted: readonly string[], name: string) =>
  tops.some(
    (event) =>
      wanted.includes(event.name) && (event.includes ?? []).some((below) => below.name === name),
  );

/** What to ask for: without what comes along anyway. What has no words here stays as it was. */
export const withoutIncluded = (wanted: readonly string[]) =>
  wanted.filter((name) => !isIncluded(wanted, name));

export type Choice = 'push' | 'all' | 'some';

export function choiceOf(wanted: readonly string[]): Choice {
  if (wanted.length === 1 && wanted[0] === 'push') return 'push';
  return EVERYTHING.every((name) => wanted.includes(name)) ? 'all' : 'some';
}

/** What a webhook asked for, in a few words. */
export function wantedInWords(wanted: readonly string[]): string {
  if (choiceOf(wanted) === 'all') return t.hearsAll;
  return t.hears({ events: list(withoutIncluded(wanted).map(eventInWords)) });
}
