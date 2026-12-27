import { flush, For, onSettled, Show } from 'solid-js';
import * as t from '#texts/hooks';
import { readText } from '../../api/session';
import { change, forget } from '../../api/page';
import type { DeliveryFacts } from '../../api/shapes-hooks';
import { Icon, State } from '../../design/Icon';
import { Time } from '../../design/Time';
import { keepPlace } from '../settings/act';
import type { Place } from './place';
import './hooks.css';

/** The way back, above a page that is below the list. The last one is where one is. */
export function Way(props: { place: Place; steps: { words: string; to?: string }[] }) {
  return (
    <p class="crumbs hook-way">
      <a href={props.place.here}>{t.webhooks}</a>
      <For each={props.steps}>
        {(step) => (
          <>
            <span class="crumb-slash">/</span>
            <Show when={step.to} fallback={<strong>{step.words}</strong>}>
              {(to) => <a href={to()}>{step.words}</a>}
            </Show>
          </>
        )}
      </For>
    </p>
  );
}

/** Whether something arrived: with its sign, and when that was or will be. */
export function DeliveryState(props: { of: DeliveryFacts }) {
  const at = () => props.of.tried_at ?? props.of.created_at;
  const tries = () => props.of.attempts;
  return (
    <span class="hook-state">
      <Show when={props.of.state === 'done'}>
        <State name="passed" word={t.arrived} />
      </Show>
      <Show when={props.of.state === 'failed'}>
        <State name="failed" word={t.failed} />
      </Show>
      <Show when={props.of.state === 'waiting'}>
        <span class="state">
          <Icon name="wait" />
          {tries() > 0 ? t.triedAgain : t.waits}
        </span>
      </Show>
      <span class="muted">
        <Time at={at()} />
      </span>
      <Show when={props.of.state === 'waiting' && tries() > 0 && props.of.next_at}>
        {(next) => <span>{t.nextTry({ count: tries(), time: () => <Time at={next()} /> })}</span>}
      </Show>
    </span>
  );
}

const SOON_MS = 2000;
/** How long before a time is due it is worth to look. */
const isSoon = (at: string | null) => !at || Date.parse(at) <= Date.now() + SOON_MS;

/** Asks for the page again as long as something on it is about to be sent. */
export function LookAgain(props: { address: string; facts: DeliveryFacts[] }) {
  onSettled(() => {
    let isAsking = false;
    const look = async () => {
      if (isAsking || document.visibilityState !== 'visible') return;
      if (!props.facts.some(({ state, next_at }) => state === 'waiting' && isSoon(next_at))) return;
      isAsking = true;
      const back = document.activeElement?.closest('section') ? keepPlace() : undefined;
      await forget(props.address);
      flush();
      back?.();
      isAsking = false;
    };
    const timer = setInterval(() => void look(), SOON_MS);
    return () => clearInterval(timer);
  });
  return null;
}

/** Sends something, and gives the uuid of its delivery. */
export const send = (place: Place, path: string) =>
  change('POST', `${place.api}/${path}`, undefined, {
    forget: [place.here],
    read: (json) => readText(json, 'uuid'),
  });
