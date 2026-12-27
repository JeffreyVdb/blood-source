import { For, Show } from 'solid-js';
import * as t from '#texts/hooks';
import type { Hook, HooksData } from '../../api/shapes-hooks';
import { Icon, State } from '../../design/Icon';
import { Time } from '../../design/Time';
import { NotOffered, Part } from '../settings/parts';
import { wantedInWords } from './events';
import { hookAddress, nameOf, placeOf } from './place';
import './hooks.css';

/** All webhooks of one place, each with how its last delivery went. */
export default function HooksSection(props: { data: HooksData }) {
  const place = () => placeOf(props.data);
  const hooks = () => props.data.hooks.list ?? [];
  return (
    <Part title={t.whoHears} about={place().about}>
      <Show when={!place().isArchived} fallback={<NotOffered>{t.archived}</NotOffered>}>
        <Show
          when={hooks().length < props.data.hooks.most}
          fallback={<NotOffered>{t.most({ count: props.data.hooks.most })}</NotOffered>}
        >
          <a class="button" href={`${place().here}/new`}>
            <Icon name="plus" />
            {t.add}
          </a>
        </Show>
      </Show>
      <Show when={hooks().length > 0} fallback={<p class="muted">{t.none}</p>}>
        <ul class="sheet rows things">
          <For each={hooks()} keyed={(hook) => hook.id}>
            {(hook) => (
              <li>
                <div class="thing">
                  <span class="thing-name">
                    <a href={hookAddress(place(), hook())}>
                      <bdi>{nameOf(hook())}</bdi>
                    </a>
                    <Show when={!hook().is_active}>
                      <span class="label">{t.off}</span>
                    </Show>
                  </span>
                  <code class="hook-url">{hook().url}</code>
                  <span class="muted">{wantedInWords(hook().events)}</span>
                </div>
                <Last hook={hook()} />
              </li>
            )}
          </For>
        </ul>
      </Show>
    </Part>
  );
}

/** How the last delivery went that is over. */
function Last(props: { hook: Hook }) {
  return (
    <span class="hook-state hook-last">
      <Show when={props.hook.last_at} fallback={<State name="skipped" word={t.nothingSent} />}>
        {(at) => (
          <>
            <State
              name={props.hook.last_state === 'failed' ? 'failed' : 'passed'}
              word={props.hook.last_state === 'failed' ? t.lastFailed : t.lastArrived}
            />
            <span class="muted">
              <Time at={at()} />
            </span>
          </>
        )}
      </Show>
    </span>
  );
}
