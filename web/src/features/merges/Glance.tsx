import { Show } from 'solid-js';
import * as t from '#texts/merges';
import type { CheckState, MergeLine } from '../../api/shapes-merges';
import { Icon, State, type StateName } from '../../design/Icon';

/** How checks look: three shapes, and always a word beside them. */
export const LOOKS: Record<CheckState, StateName> = {
  success: 'passed',
  warning: 'passed',
  pending: 'running',
  failure: 'failed',
};

/** What a merge request waits for, in a few words for a list. */
export function Glance(props: { of: MergeLine }) {
  const checks = () => {
    const { checks, checks_passed: passed, checks_total: count } = props.of;
    if (checks === '') return undefined;
    if (checks === 'failure') return t.someFailed({ passed, count });
    if (checks === 'pending') return t.someRunning({ passed, count });
    return checks === 'warning' ? t.passedWithWarnings : t.allPassed({ count });
  };
  const isOpen = () => props.of.state === 'open';
  return (
    <>
      <Show when={isOpen() && props.of.draft}>
        <State name="skipped" word={t.isDraft} />
      </Show>
      <Show when={isOpen() && checks()}>
        {(words) => <State name={LOOKS[props.of.checks as CheckState]} word={words()} />}
      </Show>
      <Show when={isOpen() && props.of.review === 'approved'}>
        <State name="passed" word={t.approved} />
      </Show>
      <Show when={isOpen() && props.of.review === 'changes'}>
        <State name="failed" word={t.changesAsked} />
      </Show>
      <Show when={isOpen() && props.of.review === 'waiting'}>
        <State name="running" word={t.waitsForReview} />
      </Show>
      <Show when={isOpen() && props.of.conflict}>
        <State name="failed" word={t.hasConflicts} />
      </Show>
    </>
  );
}

/** From which branch into which. Long names are cut, and there in full for whoever points at them. */
export function Way(props: { from: string; into: string }) {
  return (
    <span class="merge-way" title={t.fromInto({ from: props.from, into: props.into })}>
      <span class="sr">{t.fromInto({ from: props.from, into: props.into })}</span>
      <code aria-hidden="true">{props.from}</code>
      <Icon name="arrow" />
      <code aria-hidden="true">{props.into}</code>
    </span>
  );
}
