import { For, Show } from 'solid-js';
import * as t from '#texts/mirrors';
import type { Repo } from '../../api/shapes';
import type { Mirror, MirrorsData } from '../../api/shapes-mirrors';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { createAct } from '../settings/act';
import { ActButton, NotOffered, Part } from '../settings/parts';
import { intervalInWords, secondsOf } from './intervals';
import { MirrorState, needsKey, useProgress } from './parts';
import { changeMirror, mirrorAddress, mirrorsAddress, shortAddress } from './place';

/** The repository that this one follows, and those that it is pushed to, each with how it goes. */
export default function MirrorsSection(props: { data: MirrorsData }) {
  const repo = () => props.data.repo;
  const view = () => props.data.mirrors;
  const pulls = () => view().list.filter(({ direction }) => direction === 'pull');
  const pushes = () => view().list.filter(({ direction }) => direction === 'push');
  useProgress(
    () => mirrorsAddress(repo()),
    () => view().list,
  );
  return (
    <>
      <Show when={repo().archived || !view().on}>
        <NotOffered>{repo().archived ? t.archived : t.serverOff}</NotOffered>
      </Show>
      <Show when={pulls().length > 0}>
        <Part title={t.follows} about={t.followsAbout}>
          <Mirrors data={props.data} list={pulls()} />
        </Part>
      </Show>
      <Part title={t.pushedTo} about={t.pushedToAbout}>
        <Show when={!repo().archived && view().on}>
          <Show
            when={pushes().length < view().most}
            fallback={<NotOffered>{t.most({ count: view().most })}</NotOffered>}
          >
            <a class="button" href={`${mirrorsAddress(repo())}/new`}>
              <Icon name="plus" />
              {t.add}
            </a>
          </Show>
        </Show>
        <Show when={pushes().length > 0} fallback={<p class="muted">{t.none}</p>}>
          <Mirrors data={props.data} list={pushes()} />
        </Show>
      </Part>
      <Show when={pulls().length === 0 && !repo().archived && view().on}>
        <p class="muted prose">
          {t.followInstead({ link: (words) => <a href={importAddress(repo())}>{words}</a> })}
        </p>
      </Show>
    </>
  );
}

const importAddress = (repo: Repo) => `/repo/migrate?owner=${encodeURIComponent(repo.owner)}`;

function Mirrors(props: { data: MirrorsData; list: Mirror[] }) {
  const act = createAct();
  const repo = () => props.data.repo;
  const maySync = (mirror: Mirror) =>
    props.data.mirrors.on &&
    !repo().archived &&
    mirror.is_active &&
    !mirror.offered_key &&
    !mirror.state &&
    !needsKey(mirror);
  const sync = (mirror: Mirror) => {
    const here = repo();
    const send = () => changeMirror(here, 'POST', `/${mirror.id}/sync`);
    void act.run(`${mirror.id}`, send, t.syncAsked);
  };
  return (
    <>
      <FormError text={act.error()} />
      <ul class="sheet rows things">
        <For each={props.list} keyed={(mirror) => mirror.id}>
          {(mirror) => (
            <li>
              <div class="thing">
                <span class="thing-name">
                  <a href={mirrorAddress(repo(), mirror())}>
                    <bdi>{shortAddress(mirror().address)}</bdi>
                  </a>
                  <Show when={mirror().is_once}>
                    <span class="label">{t.once}</span>
                  </Show>
                </span>
                <MirrorState of={mirror()} />
                <Show when={mirror().last_error && !mirror().offered_key}>
                  <span class="mirror-problem" dir="auto">
                    {mirror().last_error}
                  </span>
                </Show>
                <span class="muted">{scheduleInWords(mirror())}</span>
              </div>
              <Show when={maySync(mirror())}>
                <ActButton
                  busy={act.busy(`${mirror().id}`)}
                  label={t.syncOne({ name: shortAddress(mirror().address) })}
                  onClick={() => sync(mirror())}
                >
                  {t.syncNow}
                </ActButton>
              </Show>
            </li>
          )}
        </For>
      </ul>
    </>
  );
}

function scheduleInWords(mirror: Mirror): string {
  if (mirror.is_once) return t.onceAbout;
  const isScheduled = secondsOf(mirror.interval) > 0;
  if (!mirror.on_push) return isScheduled ? intervalInWords(mirror.interval) : t.whenAsked;
  return isScheduled
    ? t.afterPushesAnd({ interval: intervalInWords(mirror.interval) })
    : t.afterPushes;
}
