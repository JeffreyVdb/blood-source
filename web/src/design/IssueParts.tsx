import { For, Show } from 'solid-js';
import * as t from '#texts/issue';
import type { LabelLine } from '../api/shapes-board';
import { calendar, listInWords, number } from '../app/language';
import { Avatar } from './Avatar';
import { Icon } from './Icon';
import { Swatch } from './Swatch';
import '../../../ui/issues.css';

/** What issues and merge requests look like wherever they are listed. */

/** A label of an issue: its name, with its colour beside it. */
export function IssueLabel(props: { label: LabelLine }) {
  return (
    <span class="label issue-label">
      <Swatch color={props.label.color} />
      <span dir="auto">{props.label.name}</span>
    </span>
  );
}

/** The labels of an issue. Of many, the first few and how many more there are. */
export function IssueLabels(props: { labels: LabelLine[]; most?: number }) {
  const most = () => props.most ?? Infinity;
  const rest = () => props.labels.slice(most());
  return (
    <Show when={props.labels.length > 0}>
      <span class="issue-labels">
        <For each={props.labels.slice(0, most())}>{(label) => <IssueLabel label={label} />}</For>
        <Show when={rest().length > 0}>
          <span class="muted small" title={listInWords(rest().map(({ name }) => name))}>
            {t.moreLabels({ count: rest().length })}
          </span>
        </Show>
      </span>
    </Show>
  );
}

/** People who work on something, as cells that overlap. Their names are there for screen readers. */
export function AvatarRow(props: { names: string[]; most?: number }) {
  const most = () => props.most ?? 3;
  const names = () => listInWords(props.names);
  return (
    <Show when={props.names.length > 0}>
      <span class="avatars" title={t.assignedTo({ names: names() })}>
        <For each={props.names.slice(0, most())}>{(name) => <Avatar account={name} />}</For>
        <Show when={props.names.length > most()}>
          <span class="avatars-more" aria-hidden="true">
            +{number(props.names.length - most())}
          </span>
        </Show>
        <span class="sr">{t.assignedTo({ names: names() })}</span>
      </span>
    </Show>
  );
}

type State = {
  kind: 'issue' | 'merge';
  state: 'open' | 'closed' | 'merged';
  draft: boolean;
};

/**
 * What an issue or merge request is and how it stands. What is usual at its place is only an icon,
 * and screen readers hear it in words: an open one, or whatever `isUsual` says. Everything else
 * says so.
 */
export function IssueState(props: { of: State; isUsual?: boolean }) {
  const isMerge = () => props.of.kind === 'merge';
  const isPlain = () => props.isUsual || (props.of.state === 'open' && !props.of.draft);
  const icon = () => {
    if (props.of.state === 'merged') return 'merge';
    if (isMerge()) return 'pull';
    return props.of.state === 'open' ? 'issue' : 'check';
  };
  const words = () => {
    if (props.of.state === 'merged') return t.merged;
    if (props.of.state === 'closed') return t.closed;
    if (props.of.draft) return t.draft;
    return isMerge() ? t.openMerge : t.openIssue;
  };
  return (
    <Show
      when={!isPlain()}
      fallback={
        <span class="issue-open">
          <Icon name={icon()} />
          <span class="sr">{words()}</span>
        </span>
      }
    >
      <span class={['pill', props.of.state === 'open' ? 'draft' : props.of.state]}>
        <Icon name={icon()} />
        {words()}
      </span>
    </Show>
  );
}

/** A date that is no further away needs no year. */
const NEAR = 180 * 86_400_000;

/** Until when something is due. The server means the end of that day in UTC. */
export function DueDate(props: { at: string; isOpen: boolean }) {
  const time = () => Date.parse(props.at);
  const day = () =>
    Math.abs(time() - Date.now()) < NEAR ? calendar.dayAndMonth(time()) : calendar.long(time());
  const isLate = () => props.isOpen && time() < Date.now();
  return (
    <span class={['due', { over: isLate() }]}>
      <Icon name="calendar" />
      {isLate() ? t.overdue({ day: day() }) : t.due({ day: day() })}
    </span>
  );
}
