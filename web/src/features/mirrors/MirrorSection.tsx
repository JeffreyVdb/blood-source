import { useNavigate } from '@solidjs/router';
import { createMemo, createSignal, Show } from 'solid-js';
import * as t from '#texts/mirrors';
import { forgetOnLeaving } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { Mirror, MirrorsData } from '../../api/shapes-mirrors';
import { repoAddress } from '../../app/addresses';
import { CopyButton } from '../../design/CopyButton';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { createAct } from '../settings/act';
import { ActButton, Confirm, NotOffered, Part } from '../settings/parts';
import { HostKeyQuestion, HostKeys } from './HostKeyQuestion';
import { MirrorForm } from './MirrorForm';
import { MirrorWay } from './MirrorWay';
import { MirrorState, needsKey, useProgress } from './parts';
import { changeMirror, mirrorAddress, mirrorsAddress, shortAddress } from './place';

/**
 * What was there last. A dialog on the screen still reads the mirror or the key that it has just
 * ended, and what `Show` hands down cannot be read any more by then.
 */
const createLast = <T,>(now: () => T | null | undefined) =>
  createMemo<T | null | undefined>((before) => now() ?? before);

/** One mirror: how it goes, the keys on both sides, its settings, and the end of it. */
export default function MirrorSection(props: { data: MirrorsData }) {
  const repo = () => props.data.repo;
  useProgress(
    () => {
      const { mirror } = props.data.mirrors;
      return mirrorAddress(repo(), mirror ?? { id: 0, direction: 'pull' });
    },
    () => [props.data.mirrors.mirror],
  );
  const last = createLast(() => props.data.mirrors.mirror);
  return (
    <Show when={props.data.mirrors.mirror} fallback={<NoMirror repo={repo()} />}>
      <One repo={repo()} mirror={last()!} isServerOff={!props.data.mirrors.on} />
    </Show>
  );
}

/** A copy that is complete ends by itself, and so does the page about it. */
function NoMirror(props: { repo: Repo }) {
  return (
    <>
      <MirrorWay repo={props.repo} words={t.mirror} />
      <Part title={t.isOrdinary} about={t.isOrdinaryAbout}>
        <a class="button" href={repoAddress(props.repo)}>
          {t.toRepository}
        </a>
      </Part>
    </>
  );
}

function One(props: { repo: Repo; mirror: Mirror; isServerOff: boolean }) {
  const isPull = () => props.mirror.direction === 'pull';
  const mayChange = () => !props.repo.archived && !props.isServerOff;
  const offered = createLast(() => props.mirror.offered_key);
  const refused = () => (props.repo.archived ? t.archived : t.serverOff);
  return (
    <>
      <MirrorWay repo={props.repo} words={shortAddress(props.mirror.address)} />
      <Show when={!mayChange()}>
        <NotOffered>{refused()}</NotOffered>
      </Show>
      <Show when={props.mirror.offered_key}>
        <KeyChanged
          repo={props.repo}
          mirror={props.mirror}
          offered={offered()!}
          mayChange={mayChange()}
        />
      </Show>
      <Syncs repo={props.repo} mirror={props.mirror} mayChange={mayChange()} />
      <Show when={props.mirror.public_key}>
        <OwnKey mirror={props.mirror} />
      </Show>
      <Show when={mayChange()}>
        <Part title={t.settings}>
          <MirrorForm repo={props.repo} mirror={props.mirror} />
        </Part>
      </Show>
      <Show when={!props.repo.archived}>
        <Show when={isPull()} fallback={<Remove repo={props.repo} mirror={props.mirror} />}>
          <Convert repo={props.repo} mirror={props.mirror} />
        </Show>
      </Show>
    </>
  );
}

function KeyChanged(props: {
  repo: Repo;
  mirror: Mirror;
  offered: NonNullable<Mirror['offered_key']>;
  mayChange: boolean;
}) {
  const [isAsking, setAsking] = createSignal(false);
  return (
    <Part title={t.keyChanged}>
      <div class="notice fail on-clot mirror-changed">
        <Icon name="issue" />
        <div>
          <p>{t.keyChangedAbout}</p>
          <HostKeys mirror={props.mirror} offered={props.offered} />
          <Show when={props.mayChange}>
            <button class="button quiet" type="button" onClick={() => setAsking(true)}>
              {t.lookAtKey}
            </button>
          </Show>
        </div>
      </div>
      <Show when={isAsking()}>
        <HostKeyQuestion
          repo={props.repo}
          mirror={props.mirror}
          offered={props.offered}
          onClose={() => setAsking(false)}
        />
      </Show>
    </Part>
  );
}

function Syncs(props: { repo: Repo; mirror: Mirror; mayChange: boolean }) {
  const act = createAct();
  const [isAsking, setAsking] = createSignal(false);
  const isPull = () => props.mirror.direction === 'pull';
  const sync = () => {
    const { repo, mirror } = props;
    void act.run('sync', () => changeMirror(repo, 'POST', `/${mirror.id}/sync`), t.syncAsked);
  };
  const turn = (repo: Repo, mirror: Mirror, isActive: boolean) =>
    changeMirror(repo, 'PATCH', `/${mirror.id}`, { is_active: isActive });
  const turnOff = () => {
    const { repo, mirror } = props;
    void act.run('off', () => turn(repo, mirror, false), t.switchedOff);
  };
  const goesOn = () => props.mayChange && props.mirror.is_active && !props.mirror.offered_key;
  return (
    <Part title={t.syncs}>
      <FormError text={act.error()} />
      <MirrorState of={props.mirror} />
      <Show when={!props.mirror.is_active}>
        <p class="notice">
          <span>
            {props.mirror.off_because !== 'maker'
              ? t.offAbout
              : props.mirror.maker
                ? t.offForMaker({ name: props.mirror.maker })
                : t.offForSomebody}
          </span>
        </p>
      </Show>
      <Show when={props.mirror.last_error && !props.mirror.offered_key}>
        <div class={['notice', { 'fail on-clot': props.mirror.failures > 0 }]}>
          <Icon name="issue" />
          <p class="mirror-problem" dir="auto">
            {props.mirror.last_error}
          </p>
        </div>
      </Show>
      <Show when={props.mayChange}>
        <div class="mirror-buttons">
          <Show
            when={props.mirror.is_active}
            fallback={
              <button class="button" type="button" onClick={() => setAsking(true)}>
                {t.switchOn}
              </button>
            }
          >
            <Show when={!props.mirror.offered_key && !props.mirror.state}>
              <ActButton busy={act.busy('sync')} onClick={sync}>
                {needsKey(props.mirror) ? t.keyIsThere : t.syncNow}
              </ActButton>
            </Show>
            <ActButton busy={act.busy('off')} onClick={turnOff}>
              {t.switchOff}
            </ActButton>
          </Show>
        </div>
      </Show>
      <dl class="facts sheet">
        <div>
          <dt>{isPull() ? t.comesFrom : t.goesTo}</dt>
          <dd>
            <code>{props.mirror.address}</code>
          </dd>
        </div>
        <div>
          <dt>{t.lastSynced}</dt>
          <dd>
            <Show when={props.mirror.synced_at} fallback={t.never}>
              {(at) => <Time at={at()} />}
            </Show>
          </dd>
        </div>
        <Show when={props.mirror.failures > 0 && props.mirror.tried_at}>
          {(at) => (
            <div>
              <dt>{t.lastTried}</dt>
              <dd>
                <Time at={at()} /> {t.failures({ count: props.mirror.failures })}
              </dd>
            </div>
          )}
        </Show>
        <Show when={goesOn()}>
          <div>
            <dt>{t.next}</dt>
            <dd>
              <Show
                when={props.mirror.next_at}
                fallback={props.mirror.on_push ? t.afterPushes : t.whenAsked}
              >
                {(at) => <Time at={at()} />}
              </Show>
            </dd>
          </div>
        </Show>
        <Show when={props.mirror.maker}>
          {(name) => (
            <div>
              <dt>{t.responsible}</dt>
              <dd>{name()}</dd>
            </div>
          )}
        </Show>
        <Show when={!props.mirror.offered_key && props.mirror.host_key}>
          {(key) => (
            <div>
              <dt>{t.hostKey}</dt>
              <dd>
                <code>
                  {key().kind} {key().fingerprint}
                </code>
              </dd>
            </div>
          )}
        </Show>
      </dl>
      <Show when={!props.mirror.offered_key && props.mirror.host_key}>
        <p class="hint">{t.hostKeyHint}</p>
      </Show>
      <Show when={isAsking()}>
        <Confirm
          title={t.switchOnQuestion}
          action={t.switchOn}
          act={() => turn(props.repo, props.mirror, true)}
          done={t.switchedOn}
          onClose={() => setAsking(false)}
        >
          <p>
            {isPull()
              ? t.switchOnPull
              : props.mirror.branch_filter
                ? t.replacesSome
                : t.replacesAll}
          </p>
          <p>{t.answersForIt}</p>
        </Confirm>
      </Show>
    </Part>
  );
}

function OwnKey(props: { mirror: Mirror }) {
  return (
    <Part
      title={t.ownKey}
      about={props.mirror.direction === 'pull' ? t.ownKeyReads : t.ownKeyWrites}
    >
      <div class="sheet mirror-key">
        <code>{props.mirror.public_key}</code>
        <CopyButton text={props.mirror.public_key} label={t.copyKey} />
      </div>
      <p class="hint">{t.ownKeyPrivate}</p>
    </Part>
  );
}

function Convert(props: { repo: Repo; mirror: Mirror }) {
  const navigate = useNavigate();
  const [isAsking, setAsking] = createSignal(false);
  const convert = async () => {
    const { repo, mirror } = props;
    await changeMirror(repo, 'DELETE', `/${mirror.id}`);
    navigate(mirrorsAddress(repo));
  };
  return (
    <Part title={t.convertTitle} about={t.convertAbout}>
      <button class="button quiet" type="button" onClick={() => setAsking(true)}>
        {t.convert}
      </button>
      <Show when={isAsking()}>
        <Confirm
          title={t.convertQuestion}
          action={t.convert}
          act={convert}
          done={t.converted}
          onClose={() => setAsking(false)}
        >
          <p>{t.convertStays({ address: () => <strong>{props.mirror.address}</strong> })}</p>
          <p>{t.convertEnds}</p>
          <p>{t.convertForGood}</p>
        </Confirm>
      </Show>
    </Part>
  );
}

function Remove(props: { repo: Repo; mirror: Mirror }) {
  const navigate = useNavigate();
  const [isAsking, setAsking] = createSignal(false);
  const remove = async () => {
    const { repo, mirror } = props;
    await changeMirror(repo, 'DELETE', `/${mirror.id}`);
    forgetOnLeaving();
    navigate(mirrorsAddress(repo));
  };
  return (
    <Part title={t.removeTitle} about={t.removeAbout}>
      <button class="button quiet" type="button" onClick={() => setAsking(true)}>
        {t.remove}
      </button>
      <Show when={isAsking()}>
        <Confirm
          title={t.removeQuestion}
          action={t.remove}
          act={remove}
          done={t.removed}
          onClose={() => setAsking(false)}
        >
          <p>{t.removeStays({ address: () => <strong>{props.mirror.address}</strong> })}</p>
          <Show when={props.mirror.public_key}>
            <p>{t.removeKeyThere}</p>
          </Show>
        </Confirm>
      </Show>
    </Part>
  );
}
