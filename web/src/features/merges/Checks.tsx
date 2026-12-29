import { useLocation } from '@solidjs/router';
import { createEffect, For, Show } from 'solid-js';
import * as t from '#texts/merging';
import { listInWords } from '../../app/language';
import type { Check, CheckState, MergeData } from '../../api/shapes-merges';
import { State, type StateName } from '../../design/Icon';
import { LOOKS } from './Glance';
import { missingChecks } from './standing';
import './checks.css';

export interface Checked {
  state: CheckState | '';
  items: Check[];
}

const LOOK_OF: Record<string, StateName> = {
  ...LOOKS,
  error: 'failed',
  skipped: 'skipped',
};
const WORDS: Record<string, string> = {
  success: t.checkPassed,
  warning: t.checkWarned,
  pending: t.checkRunning,
  failure: t.checkFailed,
  error: t.checkBroken,
  skipped: t.checkSkipped,
};
/** Those that need somebody come first. */
const ORDER = ['failure', 'error', 'pending', 'warning', 'skipped', 'success'];

export const lookOf = (state: string): StateName => LOOK_OF[state] ?? 'skipped';

/** How many passed, in a sentence. */
export function checksInWords({ state, items }: Checked): string {
  const passed = items.filter((one) => one.state === 'success' || one.state === 'warning').length;
  const values = { passed, count: items.length };
  if (state === 'failure') return t.checksFailed(values);
  if (state === 'pending') return t.checksRunning(values);
  if (state === 'warning') return t.checksWarned;
  if (passed < items.length) return t.checked(values);
  return t.checksPassed(values);
}

/** Keep the reader's choice through refreshes. Coming back from a job opens the list. */
export function MergeChecks(props: { data: MergeData }) {
  const location = useLocation();
  const checks = () => props.data.checks;
  const missing = () => missingChecks(props.data);
  const waiting = () => missing().length > 0 && checks().state !== 'failure';
  let box: HTMLDetailsElement | undefined;
  const visible = () => !!checks().state || missing().length > 0;
  createEffect(
    () => visible() && location.hash === '#checks',
    (back) => {
      if (back && box) {
        box.open = true;
        box.scrollIntoView({ block: 'start' });
      }
    },
  );
  return (
    <Show when={visible()}>
      <details class="checks" id="checks" ref={(el) => (box = el)}>
        <summary>
          <State
            name={waiting() ? 'running' : lookOf(checks().state)}
            word={waiting() ? t.missing : checksInWords(checks())}
          />
        </summary>
        <CheckLines items={checks().items} />
        <Show when={missing().length}>
          <p>{t.checksMissing({ count: missing().length, names: listInWords(missing()) })}</p>
        </Show>
      </details>
    </Show>
  );
}

const rank = (state: string) => {
  const index = ORDER.indexOf(state);
  return index < 0 ? ORDER.length : index;
};

/** What machines said about a commit, each with the way to where it says more. */
export function CheckLines(props: { items: Check[] }) {
  const sorted = () => props.items.toSorted((a, b) => rank(a.state) - rank(b.state));
  return (
    <ul class="merge-checks">
      <For each={sorted()} keyed={(check) => check.context}>
        {(check) => <CheckLine check={check()} />}
      </For>
    </ul>
  );
}

/** Only an address of the web is a link. Whoever reports a check can write anything there. */
export const webAddress = (url: string) => {
  try {
    const { protocol, href, origin, pathname, search, hash } = new URL(url, window.location.origin);
    // One of our own stays in this page. Two slashes at the front would lead to another server.
    if (origin === window.location.origin && !pathname.startsWith('//'))
      return pathname + search + hash;
    return protocol === 'https:' || protocol === 'http:' ? href : undefined;
  } catch {
    return undefined;
  }
};

function CheckLine(props: { check: Check }) {
  const to = () => (props.check.url ? webAddress(props.check.url) : undefined);
  return (
    <li>
      <State
        name={lookOf(props.check.state)}
        word={WORDS[props.check.state] ?? props.check.state}
      />
      <span class="check-name">
        <Show when={to()} fallback={<strong dir="auto">{props.check.context}</strong>}>
          {(to) => (
            <a href={to()} rel="noreferrer" dir="auto">
              {props.check.context}
            </a>
          )}
        </Show>
        <Show
          when={props.check.description && props.check.description !== WORDS[props.check.state]}
        >
          <span class="muted small" dir="auto">
            {props.check.description}
          </span>
        </Show>
      </span>
    </li>
  );
}

/** The same for a page that has only this of them, such as that of a commit. */
export default function Checks(props: { of: Checked }) {
  return (
    <details class="checks" open={props.of.state !== 'success'}>
      <summary>
        <State name={lookOf(props.of.state)} word={checksInWords(props.of)} />
      </summary>
      <CheckLines items={props.of.items} />
    </details>
  );
}
