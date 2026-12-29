import { Match, Show, Switch } from 'solid-js';
import * as t from '#texts/mirror-note';
import type { MirrorSource, Repo } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';
import { Icon, State } from '../../design/Icon';
import { Time } from '../../design/Time';
import './mirror-note.css';

/** On the first page of a mirror: what it follows, when it was last in step, and why nobody can push. */
export default function MirrorNote(props: { repo: Repo; mirror: NonNullable<Repo['mirror']> }) {
  const source = () => props.mirror.source;
  const time = () => <Time at={props.mirror.synced_at ?? ''} />;
  const address = () => <Address of={source()?.address ?? ''} />;
  return (
    <div class="mirror-note">
      <Icon name="link" />
      <div>
        <p>
          <Switch>
            <Match when={source()?.once}>{t.copyFrom({ address })}</Match>
            <Match when={source() && props.mirror.synced_at}>{t.mirrorOf({ address, time })}</Match>
            <Match when={source()}>{t.mirrorOfNever({ address })}</Match>
            <Match when={props.mirror.synced_at}>{t.mirror({ time })}</Match>
            <Match when={true}>{t.mirrorNever}</Match>
          </Switch>{' '}
          {source()?.once ? t.noPushYet : t.noPush}
        </p>
        <Show when={source()}>
          {(source) => (
            <p class="mirror-note-more">
              <Trouble with={source()} />
              <a href={`${repoAddress(props.repo)}/settings/mirrors/pull`}>{t.settings}</a>
            </p>
          )}
        </Show>
      </div>
    </div>
  );
}

/** Only what is not as it should be. */
function Trouble(props: { with: MirrorSource }) {
  return (
    <Switch>
      <Match when={!props.with.active}>
        <State name="skipped" word={t.isOff} />
      </Match>
      <Match when={props.with.key_changed}>
        <State name="failed" word={t.keyChanged} />
      </Match>
      <Match when={props.with.failures > 0}>
        <State name="failed" word={t.failed} />
      </Match>
      <Match when={props.with.problem}>
        <span class="state">
          <Icon name="issue" />
          {t.partly}
        </span>
      </Match>
    </Switch>
  );
}

/** Another server's, so only the ways that a browser can go are links. */
export function Address(props: { of: string }) {
  return (
    <Show when={/^https?:\/\//i.test(props.of)} fallback={<code>{props.of}</code>}>
      <a href={props.of} rel="nofollow noopener noreferrer external">
        {props.of.replace(/^https?:\/\//i, '')}
      </a>
    </Show>
  );
}
