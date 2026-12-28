import type { JSX } from '@solidjs/web';
import { For, Show } from 'solid-js';
import * as d from '#texts/discussion';
import * as t from '#texts/events';
import type { Repo } from '../../api/shapes';
import type { TimelineEntry } from '../../api/shapes-issues';
import { accountAddress, commitAddress, repoAddress, shortId } from '../../app/addresses';
import { duration } from '../../app/duration';
import { Icon, type IconName } from '../../design/Icon';
import { Time } from '../../design/Time';
import { nameOf } from './AvatarRow';
import { outcome } from './grouping';
import { LabelChip } from './LabelChip';
import { Person } from './Person';
import { dayOf } from './State';
import { WritingIcon, type WritingIconName } from './WritingIcon';

/** Something that happened, as one quiet line: who, what, and when. */
export function EventLine(props: {
  /** One entry, or several of one person that belong together: see `grouped`. */
  group: TimelineEntry[];
  repo: Repo;
  /** It happened to a merge request. */
  merge?: boolean;
}) {
  const entry = () => props.group[0]!;
  return (
    <div class="event" id={`event-${entry().id}`} tabindex="-1">
      <span class="event-icon">{iconOf(entry())}</span>
      <p>{sentence(props.group, props.repo, props.merge ?? false)}</p>
    </div>
  );
}

const ICONS: Record<string, IconName> = {
  labelled: 'tag',
  unlabelled: 'tag',
  assigned: 'person',
  unassigned: 'person',
  milestone: 'milestone',
  due: 'calendar',
  locked: 'lock',
  referenced: 'link',
  'dependency-added': 'link',
  'dependency-removed': 'link',
  'blocks-added': 'link',
  'blocks-removed': 'link',
  'time-added': 'history',
  'time-removed': 'history',
  estimate: 'history',
  reopened: 'issue',
  pushed: 'commit',
  'head-deleted': 'branch',
  'head-restored': 'branch',
  'base-changed': 'branch',
  merged: 'merge',
  'auto-merge': 'wait',
  'auto-merge-ended': 'close',
  draft: 'pull',
  ready: 'pull',
};
const WRITING: Record<string, WritingIconName> = {
  renamed: 'pencil',
  unlocked: 'unlock',
  pinned: 'pin',
  unpinned: 'pin',
  'review-requested': 'eye',
  'review-unrequested': 'eye',
  review: 'eye',
  'review-dismissed': 'eye',
  'review-restored': 'eye',
};
function iconOf({ kind, detail }: TimelineEntry): JSX.Element {
  const writing = WRITING[kind];
  if (writing) return <WritingIcon name={writing} />;
  const closed = detail.reason === 'not-planned' ? 'close' : 'check';
  return <Icon name={ICONS[kind] ?? (kind === 'closed' ? closed : 'history')} />;
}

const word = (value: unknown) => (typeof value === 'string' ? value : '');

/** Why it was locked, as the server knows it. Another reason stands as it is. */
export const lockReason = (reason: string) =>
  ({
    resolved: t.resolved,
    spam: t.spam,
    'too heated': t.tooHeated,
    'off-topic': t.offTopic,
  })[reason] ?? reason;

function sentence(group: TimelineEntry[], repo: Repo, merge: boolean): JSX.Element {
  const entry = group[0]!;
  const { detail, commit, issue } = entry;
  const by = {
    person: () => <Person of={entry.actor} cell />,
    time: () => (
      <span class="muted">
        <Time at={entry.at} />
      </span>
    ),
  };
  const from = () => <s dir="auto">{word(detail.from)}</s>;
  const to = () => <strong dir="auto">{word(detail.to)}</strong>;
  const branch = () => <code>{word(detail.branch)}</code>;
  switch (entry.kind) {
    case 'closed': {
      if (commit)
        return t.closedByCommit({ ...by, commit: () => <CommitLink of={commit} at={repo} /> });
      if (issue) return t.closedByMerge({ ...by, issue: () => <IssueLink of={issue} at={repo} /> });
      if (merge) return t.closedMerge(by);
      if (detail.reason === 'not-planned') return t.closedNotPlanned(by);
      if (detail.reason === 'duplicate') return t.closedDuplicate(by);
      return t.closedDone(by);
    }
    case 'reopened':
      return t.reopened(by);
    case 'renamed':
      return t.renamed({ ...by, from, to });
    case 'labelled':
    case 'unlabelled': {
      const { added, removed } = outcome(group, 'labelled', ({ detail }) => detail.label);
      const labels = (all: TimelineEntry[]) => () => (
        <span class="chips">
          <For each={all}>
            {({ detail }) => (
              <LabelChip label={{ name: word(detail.name), color: word(detail.color) }} />
            )}
          </For>
        </span>
      );
      if (removed.length === 0) return t.labelled({ ...by, labels: labels(added) });
      if (added.length === 0) return t.unlabelled({ ...by, labels: labels(removed) });
      return t.relabelled({ ...by, labels: labels(added), others: labels(removed) });
    }
    case 'assigned':
    case 'unassigned': {
      const [only] = group;
      if (
        group.length === 1 &&
        only?.person?.account &&
        only.person.account === entry.actor.account
      )
        return entry.kind === 'assigned' ? t.assignedSelf(by) : t.unassignedSelf(by);
      const { added, removed } = outcome(group, 'assigned', ({ detail }) => detail.account);
      if (removed.length === 0) return t.assigned({ ...by, people: people(added) });
      if (added.length === 0) return t.unassigned({ ...by, people: people(removed) });
      return t.reassigned({ ...by, people: people(added), others: people(removed) });
    }
    case 'milestone': {
      const link = (id: unknown, title: unknown) => () => (
        <Show when={id} fallback={<strong dir="auto">{word(title)}</strong>}>
          <a
            href={`${repoAddress(repo)}/${merge ? 'pulls' : 'issues'}?milestone=${String(id)}`}
            dir="auto"
          >
            {word(title)}
          </a>
        </Show>
      );
      const before = link(detail.from, detail.from_title);
      const after = link(detail.to, detail.to_title);
      if (!detail.to_title) return t.milestoneRemoved({ ...by, milestone: before });
      if (!detail.from_title) return t.milestoneSet({ ...by, milestone: after });
      return t.milestoneChanged({ ...by, from: before, to: after });
    }
    case 'due': {
      const day = (at: unknown) => dayOf(new Date(Number(at)).toISOString());
      if (detail.to == null) return t.dueRemoved(by);
      return t.dueSet({ ...by, day: day(detail.to) });
    }
    case 'locked':
      return word(detail.reason)
        ? t.lockedBecause({ ...by, reason: lockReason(word(detail.reason)) })
        : t.locked(by);
    case 'unlocked':
      return t.unlocked(by);
    case 'pinned':
      return t.pinned(by);
    case 'unpinned':
      return t.unpinned(by);
    case 'referenced': {
      if (commit) {
        const there = { ...by, commit: () => <CommitLink of={commit} at={repo} /> };
        return detail.closes ? t.willCloseInCommit(there) : t.mentionedInCommit(there);
      }
      if (issue) {
        const there = {
          ...by,
          issue: () => <IssueLink of={issue} at={repo} comment={detail.comment} />,
        };
        return detail.closes ? t.willCloseInMerge(there) : t.mentionedInIssue(there);
      }
      return t.mentioned(by);
    }
    case 'dependency-added':
    case 'dependency-removed':
    case 'blocks-added':
    case 'blocks-removed': {
      if (!issue) return t.somethingElse(by);
      const there = { ...by, issue: () => <IssueLink of={issue} at={repo} /> };
      if (entry.kind === 'dependency-added') return t.waitsFor(there);
      if (entry.kind === 'dependency-removed') return t.waitsNoMore(there);
      return entry.kind === 'blocks-added' ? t.blocks(there) : t.blocksNoMore(there);
    }
    case 'time-added':
    case 'time-removed': {
      const { person } = entry;
      const there = { ...by, length: duration(Number(detail.seconds) || 0) };
      const own = !person?.account || person.account === entry.actor.account;
      const whose = { ...there, other: () => <Person of={person ?? entry.actor} cell /> };
      if (entry.kind === 'time-added') return own ? t.timeAdded(there) : t.timeAddedFor(whose);
      return own ? t.timeRemoved(there) : t.timeRemovedOf(whose);
    }
    case 'estimate': {
      const length = Number(detail.to) || 0;
      return length > 0 ? t.estimated({ ...by, length: duration(length) }) : t.estimateRemoved(by);
    }
    case 'pushed': {
      const count = Number(detail.commits) || 0;
      if (detail.forced) return t.forcePushed(by);
      return count > 0 ? t.pushed({ ...by, count }) : t.pushedSome(by);
    }
    case 'head-deleted':
      return t.branchDeleted({ ...by, branch });
    case 'head-restored':
      return t.branchRestored({ ...by, branch });
    case 'base-changed':
      return t.baseChanged({
        ...by,
        from: () => <code>{word(detail.from)}</code>,
        to: () => <code>{word(detail.to)}</code>,
      });
    case 'draft':
      return t.draft(by);
    case 'ready':
      return t.ready(by);
    case 'review-requested':
    case 'review-unrequested': {
      const { added, removed } = outcome(group, 'review-requested', ({ detail }) => detail.account);
      if (removed.length === 0) return t.reviewRequested({ ...by, people: people(added) });
      if (added.length === 0) return t.reviewUnrequested({ ...by, people: people(removed) });
      return t.reviewersChanged({ ...by, people: people(added), others: people(removed) });
    }
    case 'review':
      return t.reviewed(by);
    case 'review-dismissed':
      return word(detail.reason)
        ? t.reviewDismissedBecause({ ...by, reason: word(detail.reason) })
        : t.reviewDismissed(by);
    case 'review-restored':
      return t.reviewRestored(by);
    case 'merged': {
      const id = word(detail.commit);
      return id
        ? t.mergedAs({
            ...by,
            commit: () => (
              <CommitLink of={{ id, owner: repo.owner, repository: repo.name }} at={repo} />
            ),
          })
        : t.merged(by);
    }
    case 'auto-merge':
      return t.autoMerge(by);
    case 'auto-merge-ended':
      if (detail.reason === 'edited') return t.autoMergeEndedByEdit(by);
      return detail.reason === 'token'
        ? t.autoMergeEndedByToken({ time: by.time })
        : t.autoMergeEnded(by);
    default:
      // A newer server may know more than this interface.
      return t.somethingElse(by);
  }
}

const people = (all: TimelineEntry[]) => () => (
  <For each={all}>
    {({ person }, place) => (
      <>
        {place() > 0 ? ', ' : ''}
        <Show
          when={person?.account}
          fallback={<strong>{person ? nameOf(person) : d.deletedAccount}</strong>}
        >
          {(account) => <a href={accountAddress(account())}>{nameOf(person!)}</a>}
        </Show>
      </>
    )}
  </For>
);

type Place = { owner: string; repository: string };
const isElsewhere = (of: Place, at: Repo) => of.owner !== at.owner || of.repository !== at.name;

function CommitLink(props: { of: Place & { id: string }; at: Repo }) {
  return (
    <a href={commitAddress({ owner: props.of.owner, name: props.of.repository }, props.of.id)}>
      <Show when={isElsewhere(props.of, props.at)}>
        {props.of.owner}/{props.of.repository}@
      </Show>
      <code>{shortId(props.of.id)}</code>
    </a>
  );
}

function IssueLink(props: {
  of: NonNullable<TimelineEntry['issue']>;
  at: Repo;
  comment?: unknown;
}) {
  const to = () =>
    `${repoAddress({ owner: props.of.owner, name: props.of.repository })}/${props.of.merge ? 'pulls' : 'issues'}/${props.of.number}${props.comment ? `#issuecomment-${String(props.comment)}` : ''}`;
  return (
    <a href={to()}>
      <bdi>{props.of.title}</bdi>{' '}
      <span class="muted num">
        <Show when={isElsewhere(props.of, props.at)}>
          {props.of.owner}/{props.of.repository}
        </Show>
        #{props.of.number}
      </span>
    </a>
  );
}
