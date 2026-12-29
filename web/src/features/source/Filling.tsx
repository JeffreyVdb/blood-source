import { createSignal, Match, onSettled, Show, Switch } from 'solid-js';
import * as t from '#texts/mirror-note';
import { change } from '../../api/page';
import type { MirrorSource, Repo } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';
import { FormError } from '../../design/Field';
import { Icon, State } from '../../design/Icon';
import { Time } from '../../design/Time';
import { createAct } from '../settings/act';
import { ActButton } from '../settings/parts';
import { Address } from './MirrorNote';
import './mirror-note.css';

/** A mirror without anything in it yet: the first sync, how long it takes, and what to do when it fails. */
export default function Filling(props: { repo: Repo }) {
  return (
    <Show when={props.repo.mirror?.source} fallback={<ForReaders />}>
      {(source) => <First repo={props.repo} source={source()} />}
    </Show>
  );
}

function ForReaders() {
  return (
    <section class="sheet filling">
      <h2 class="title">{t.nothingYet}</h2>
      <p>{t.nothingYetAbout}</p>
    </section>
  );
}

/** After this long, whoever waits wants to know what could be the matter. */
const LONG_MS = 30_000;

function First(props: { repo: Repo; source: MirrorSource }) {
  const act = createAct();
  const [isLong, setLong] = createSignal(false);
  onSettled(() => {
    const timer = setTimeout(() => setLong(true), LONG_MS);
    return () => clearTimeout(timer);
  });
  const home = () => repoAddress(props.repo);
  const mirror = () => `${home()}/settings/mirrors/pull`;
  const hasFailed = () => props.source.failures > 0;
  const needsKey = () => props.source.address.startsWith('ssh:') && !props.source.tried_at;
  const mayAct = () => !props.repo.archived;
  const again = () => {
    const at = home();
    void act.run(
      'again',
      () => change('POST', `/api/v1/repos${at}/mirror-sync`, undefined, { forget: [at] }),
      t.askedAgain,
    );
  };
  return (
    <section class="sheet filling">
      <h2 class="title">{props.source.once ? t.copying : t.firstSync}</h2>
      <p>{t.from({ address: () => <Address of={props.source.address} /> })}</p>
      <div role="status">
        <Switch>
          <Match when={!props.source.active}>
            <State name="skipped" word={t.isOff} />
          </Match>
          <Match when={props.source.key_changed}>
            <State name="failed" word={t.keyChanged} />
          </Match>
          <Match when={props.source.state === 'running'}>
            <span class="filling-state">
              <State name="running" word={t.running} />
              <Show when={props.source.tried_at}>
                {(at) => <span class="muted">{t.began({ time: () => <Time at={at()} /> })}</span>}
              </Show>
            </span>
            <p>{t.runningAbout}</p>
          </Match>
          <Match when={props.source.state === 'waiting'}>
            <span class="state">
              <Icon name="wait" />
              {t.waiting}
            </span>
            <p>{isLong() ? t.waitingLong : t.waitingAbout}</p>
          </Match>
          <Match when={hasFailed()}>
            <span class="filling-state">
              <State name="failed" word={t.firstFailed} />
              <Show when={props.source.tried_at}>
                {(at) => (
                  <span class="muted">
                    <Time at={at()} />
                  </span>
                )}
              </Show>
            </span>
          </Match>
          <Match when={needsKey()}>
            <span class="state">
              <Icon name="key" />
              {t.needsKey}
            </span>
            <p>{t.needsKeyAbout}</p>
          </Match>
          <Match when={props.repo.mirror?.synced_at}>
            <State name="passed" word={t.isEmpty} />
            <p>{t.isEmptyAbout}</p>
          </Match>
        </Switch>
      </div>
      <Show when={props.source.problem && !props.source.key_changed}>
        <div class={['notice', { 'fail on-clot': hasFailed() }]}>
          <Icon name="issue" />
          <p dir="auto">{props.source.problem}</p>
        </div>
      </Show>
      <FormError text={act.error()} />
      <Show when={mayAct()}>
        <div class="filling-ways">
          <Show
            when={
              hasFailed() && !props.source.state && props.source.active && !props.source.key_changed
            }
          >
            <ActButton busy={act.busy('again')} onClick={again}>
              {t.tryAgain}
            </ActButton>
          </Show>
          <a class={['button', { quiet: !needsKey() }]} href={mirror()}>
            {needsKey() ? t.showKey : hasFailed() ? t.changeSource : t.settings}
          </a>
          <Show when={hasFailed() && props.repo.permission === 'owner'}>
            <a class="button quiet" href={`${home()}/settings/danger`}>
              {t.deleteIt}
            </a>
          </Show>
        </div>
      </Show>
    </section>
  );
}
