import { Match, Show, Switch } from 'solid-js';
import * as t from '#texts/mirrors';
import type { Mirror } from '../../api/shapes-mirrors';
import { Icon, State } from '../../design/Icon';
import { Time } from '../../design/Time';
import { useLookingAgain } from '../actions/look-again';
import './mirrors.css';

/** For SSH, before anything was tried: the other server does not know the key yet. */
export const needsKey = (mirror: Mirror) =>
  mirror.public_key !== '' && !mirror.tried_at && !mirror.synced_at && !mirror.state;

/** How it goes with a mirror, with its sign, a word and when that was. */
export function MirrorState(props: { of: Mirror }) {
  const isWell = () => props.of.synced_at !== null && props.of.failures === 0;
  return (
    <span class="mirror-state">
      <Switch fallback={<State name="skipped" word={t.neverSynced} />}>
        <Match when={!props.of.is_active}>
          <State name="skipped" word={t.isOff} />
        </Match>
        <Match when={props.of.offered_key}>
          <State name="failed" word={t.keyChanged} />
        </Match>
        <Match when={props.of.state === 'running'}>
          <State name="running" word={t.running} />
          <Show when={props.of.tried_at}>
            {(at) => <span class="muted">{t.began({ time: () => <Time at={at()} /> })}</span>}
          </Show>
        </Match>
        <Match when={props.of.state === 'waiting'}>
          <span class="state">
            <Icon name="wait" />
            {t.waiting}
          </span>
        </Match>
        <Match when={props.of.failures > 0}>
          <State name="failed" word={t.failed} />
          <Show when={props.of.tried_at}>{(at) => <Ago at={at()} />}</Show>
        </Match>
        <Match when={isWell() && props.of.last_error}>
          <span class="state">
            <Icon name="issue" />
            {t.partly}
          </span>
          <Ago at={props.of.synced_at ?? ''} />
        </Match>
        <Match when={isWell()}>
          <State name="passed" word={t.synced} />
          <Ago at={props.of.synced_at ?? ''} />
        </Match>
        <Match when={needsKey(props.of)}>
          <span class="state">
            <Icon name="key" />
            {t.needsKey}
          </span>
        </Match>
      </Switch>
    </span>
  );
}

const Ago = (props: { at: string }) => (
  <span class="muted">
    <Time at={props.at} />
  </span>
);

const AGAIN_MS = 3000;

/** Asks for the page again as long as something on it is under way. */
export const useProgress = (address: () => string, mirrors: () => (Mirror | null)[]) =>
  useLookingAgain(address, () => (mirrors().some((one) => one?.state) ? AGAIN_MS : undefined));
