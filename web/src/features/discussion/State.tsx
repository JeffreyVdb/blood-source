import * as t from '#texts/discussion';
import type { CloseReason, IssueLine } from '../../api/shapes-issues';
import { calendar } from '../../app/language';
import { Icon, type IconName } from '../../design/Icon';
import './discussion.css';

type Stand = Pick<IssueLine, 'merge' | 'draft' | 'state'> & { reason?: CloseReason | null };

/** How an issue or merge request stands: an icon and a word. */
export function StatePill(props: { of: Stand }) {
  const style = () => {
    if (props.of.state === 'open') return props.of.draft ? 'draft' : 'open';
    return props.of.state;
  };
  return (
    <span class={['pill', style()]}>
      <Icon name={iconOf(props.of)} />
      {wordsFor(props.of)}
    </span>
  );
}

/** The same as an icon alone, for lists. Screen readers get the words. */
export function StateIcon(props: { of: Stand }) {
  return (
    <span class={['state-icon', props.of.state]} title={longWordsFor(props.of)}>
      <Icon name={iconOf(props.of)} />
      <span class="sr">{longWordsFor(props.of)}</span>
    </span>
  );
}

function iconOf({ merge, state, reason }: Stand): IconName {
  if (state === 'merged') return 'merge';
  if (state === 'open') return merge ? 'pull' : 'issue';
  if (merge || reason === 'not-planned') return 'close';
  return reason === 'duplicate' ? 'copy' : 'check';
}

function wordsFor({ draft, state, reason }: Stand): string {
  if (state === 'merged') return t.merged;
  if (state === 'open') return draft ? t.draft : t.open;
  if (reason === 'not-planned') return t.notPlanned;
  if (reason === 'duplicate') return t.duplicate;
  return reason === 'done' ? t.done : t.closed;
}

function longWordsFor(of: Stand): string {
  if (of.merge) {
    if (of.state === 'merged') return t.mergedMerge;
    if (of.state === 'closed') return t.closedMerge;
    return of.draft ? t.draftMerge : t.openMerge;
  }
  if (of.state === 'open') return t.openIssue;
  if (of.reason === 'not-planned') return t.issueNotPlanned;
  if (of.reason === 'duplicate') return t.issueDuplicate;
  return t.closedIssue;
}

/** A day that is no further away than this needs no year. */
const NEAR_MS = 180 * 24 * 60 * 60 * 1000;

/** A day in words. The server means the day in UTC. */
export const dayOf = (at: string) => {
  const time = Date.parse(at);
  return Math.abs(time - Date.now()) < NEAR_MS ? calendar.dayAndMonth(time) : calendar.long(time);
};

/** Until when something is to be done. A day that has passed says so while it is open. */
export function DueDate(props: {
  at: string;
  open: boolean;
  /** Below a heading that says already what the date is. */
  plain?: boolean;
}) {
  const isLate = () => props.open && Date.parse(props.at) < Date.now();
  return (
    <span class={['due-date', { late: isLate() }]} title={calendar.full(Date.parse(props.at))}>
      <Icon name={isLate() ? 'issue' : 'calendar'} />
      {isLate()
        ? t.wasDue({ day: dayOf(props.at) })
        : props.plain
          ? dayOf(props.at)
          : t.due({ day: dayOf(props.at) })}
    </span>
  );
}
