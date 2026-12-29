import type { JSX } from '@solidjs/web';
import { createEffect, createSignal, For, Show, untrack } from 'solid-js';
import * as settings from '#texts/settings';
import * as t from '#texts/large-files';
import { getJson } from '../../api/client';
import { change, forget } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { FileLock, LargeFile, LargeFilesData, Locks } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { sizeInWords } from '../../app/size';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Time } from '../../design/Time';
import { createAct } from '../settings/act';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, Part } from '../settings/parts';
import { largeApi } from './large-setup';
import { Command, LargeSetupForm } from './LargeSetupForm';
import { Tick } from './Tick';
import './large-files.css';

const MB = 1_000_000;
/** So many of a list are shown at first. */
const FIRST = 10;
const AGAIN_MS = 3000;
const FORCE = 'git push --force --all';

/** Files in Git LFS, those in ordinary commits, and how the one becomes the other. */
export default function LargeFilesSection(props: { data: LargeFilesData }) {
  return (
    <>
      <LargeSetupForm repo={props.data.repo} setup={props.data.setup} />
      <Rules data={props.data} />
      <Files data={props.data} />
      <LockList repo={props.data.repo} first={props.data.locks} />
      <History data={props.data} />
    </>
  );
}

const changeHere = (repo: Repo, method: 'PUT' | 'DELETE' | 'POST', below = '', body?: object) =>
  change(method, largeApi(repo) + below, body, { forget: [`${repoAddress(repo)}/settings`] });

function Rules(props: { data: LargeFilesData }) {
  const now = () => props.data.large_files;
  const { busy, at, submit, keep } = createSettingsForm<'on' | 'limit'>({
    check: ({ limit }) =>
      limit.trim() === '' || Number(limit.replace(',', '.')) > 0
        ? undefined
        : { at: 'limit', text: t.enterNumber },
    send: ({ on, limit }) =>
      changeHere(props.data.repo, 'PUT', '', {
        on: on === 'on',
        most_in_commit: Math.round(Number(limit.replace(',', '.')) * MB),
      }),
    saved: t.saved,
    explain: (error) =>
      error.code === 'limit-too-small' ? { at: 'limit', text: error.message } : undefined,
  });
  return (
    <Part title={t.rules}>
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <Tick name="on" on={now().on} words={t.takes} hint={t.takesHint} />
        <TextField
          name="limit"
          label={t.limit}
          hint={t.limitHint}
          value={String((now().most_in_commit ?? 0) / MB || '')}
          error={at('limit')}
        />
        <SendButton busy={busy()}>{settings.save}</SendButton>
      </form>
    </Part>
  );
}

/** A list of which the first ones are enough for most people. */
function Shortened<T>(props: {
  all: T[];
  key: (one: T) => string;
  children: (one: T) => JSX.Element;
}) {
  const [isWhole, setWhole] = createSignal(false);
  const shown = () => (isWhole() ? props.all : props.all.slice(0, FIRST));
  return (
    <>
      <ul class="sheet rows things">
        <For each={shown()} keyed={(one) => props.key(one)}>
          {(one) => <li>{props.children(one())}</li>}
        </For>
      </ul>
      <Show when={props.all.length > shown().length}>
        <button class="button quiet" type="button" onClick={() => setWhole(true)}>
          {t.showAll({ number: props.all.length })}
        </button>
      </Show>
    </>
  );
}

/** Asks for the settings again while the server is still working on something that they show. */
function createPolling(isWorking: () => boolean, repo: () => Repo) {
  createEffect(isWorking, (isGoing) => {
    if (!isGoing) return;
    const address = `${repoAddress(untrack(repo))}/settings`;
    const timer = setInterval(() => void forget(address), AGAIN_MS);
    return () => clearInterval(timer);
  });
}

function Files(props: { data: LargeFilesData }) {
  const now = () => props.data.large_files;
  const isLooking = () => now().removal?.looking ?? false;
  createPolling(isLooking, () => props.data.repo);
  const [isRemoving, setRemoving] = createSignal(false);
  return (
    <Part title={t.files}>
      <Show when={now().incomplete}>
        <p class="notice wait">{t.looking}</p>
      </Show>
      <Show when={now().count > 0} fallback={<p class="muted">{t.noFiles}</p>}>
        <p>{t.total({ count: now().count, size: sizeInWords(now().bytes) })}</p>
        <Shortened all={now().files} key={(file) => file.sha256}>
          {(file) => <FileRow file={file} />}
        </Shortened>
        <Show when={now().count > now().files.length}>
          <p class="muted">{t.firstShown({ number: now().files.length })}</p>
        </Show>
        <Show when={now().unused > 0}>
          <p>{t.unusedTotal({ count: now().unused, size: sizeInWords(now().unused_bytes) })}</p>
          <Show when={!isLooking()}>
            <button class="button quiet" type="button" onClick={() => setRemoving(true)}>
              {t.removeUnused}
            </button>
          </Show>
        </Show>
      </Show>
      <div role="status">
        <Show when={now().removal}>{(removal) => <Removal removal={removal()} />}</Show>
      </div>
      <Show when={isRemoving()}>
        <Confirm
          title={t.removeUnused}
          action={t.removeUnused}
          done={t.removalAsked}
          act={() => changeHere(props.data.repo, 'DELETE', '/unused')}
          onClose={() => setRemoving(false)}
        >
          <p>{t.removeUnusedAbout}</p>
        </Confirm>
      </Show>
    </Part>
  );
}

/** What became of the unused files that somebody wanted to go. */
function Removal(props: { removal: NonNullable<LargeFilesData['large_files']['removal']> }) {
  const time = () => <Time at={props.removal.ended_at!} />;
  return (
    <Show when={!props.removal.looking} fallback={<p class="notice wait">{t.removalLooking}</p>}>
      <Show
        when={!props.removal.failed}
        fallback={<p>{props.removal.clock_ahead ? t.removalClockAhead : t.removalFailed}</p>}
      >
        <Show when={props.removal.ended_at}>
          <p class="muted">
            {props.removal.count > 0
              ? t.removalDone({
                  count: props.removal.count,
                  size: sizeInWords(props.removal.bytes),
                  time,
                })
              : t.removalNothing({ time })}
          </p>
        </Show>
      </Show>
    </Show>
  );
}

const CAME = { upload: t.came, fork: t.cameByFork, merge: t.cameByMerge };

function FileRow(props: { file: LargeFile }) {
  const path = () => props.file.paths[0];
  return (
    <>
      <div class="thing">
        <span class="thing-name">
          <Show when={path()} fallback={<span class="muted">{t.noPlace}</span>}>
            {(path) => <code>{path()}</code>}
          </Show>
          <Show when={props.file.places > 1}>
            <span class="muted small" title={props.file.paths.join('\n')}>
              {t.alsoAt({ count: props.file.places - 1 })}
            </span>
          </Show>
          <Show when={props.file.unused_since}>
            <span class="label">{t.unused}</span>
          </Show>
        </span>
        <span class="muted">
          <Show
            when={props.file.unused_since}
            fallback={CAME[props.file.came_by]({ time: () => <Time at={props.file.added_at} /> })}
          >
            {(since) => t.unusedSince({ since: () => <Time at={since()} /> })}
          </Show>
        </span>
      </div>
      <span class="num large-size">{sizeInWords(props.file.size)}</span>
    </>
  );
}

function LockList(props: { repo: Repo; first: Locks }) {
  const [more, setMore] = createSignal<Locks>();
  const [asked, setAsked] = createSignal<FileLock>();
  const act = createAct();
  const locks = () => [...props.first.locks, ...(more()?.locks ?? [])];
  const next = () => (more() ? more()!.next : props.first.next);
  const show = () => {
    const path = `${largeApi(props.repo)}/locks?after=${next()}`;
    return act.run('more', async () => {
      const found = await getJson(path, { read: (json) => json as Locks });
      setMore((now) => ({ locks: [...(now?.locks ?? []), ...found.locks], next: found.next }));
    });
  };
  const unlock = async ({ id }: FileLock) => {
    await changeHere(
      untrack(() => props.repo),
      'DELETE',
      `/locks/${id}`,
    );
    setMore((now) => now && { ...now, locks: now.locks.filter((one) => one.id !== id) });
  };
  return (
    <Part title={t.locks} about={t.locksAbout}>
      <Show when={locks().length > 0} fallback={<p>{t.noLocks}</p>}>
        <ul class="sheet rows things">
          <For each={locks()} keyed={(lock) => lock.id}>
            {(lock) => (
              <li>
                <div class="thing">
                  <span class="thing-name">
                    <code>{lock().path}</code>
                  </span>
                  <span class="muted">
                    {t.lockedBy({
                      person: lock().owner,
                      time: () => <Time at={lock().locked_at} />,
                    })}
                  </span>
                </div>
                <ActButton
                  label={t.unlockLabel({ path: lock().path })}
                  onClick={() => setAsked(lock())}
                >
                  {t.unlock}
                </ActButton>
              </li>
            )}
          </For>
        </ul>
        <FormError text={act.error()} />
        <Show when={next() !== null}>
          <ActButton busy={act.busy('more')} onClick={() => void show()}>
            {t.moreLocks}
          </ActButton>
        </Show>
      </Show>
      <Show when={asked()} keyed>
        {(lock) => (
          <Confirm
            title={t.unlock}
            action={t.unlock}
            done={t.unlocked}
            act={() => unlock(lock)}
            onClose={() => setAsked(undefined)}
          >
            <p>{t.unlockAbout({ person: lock.owner, path: lock.path })}</p>
          </Confirm>
        )}
      </Show>
    </Part>
  );
}

function History(props: { data: LargeFilesData }) {
  const now = () => props.data.history;
  const act = createAct();
  createPolling(
    () => now().looking,
    () => props.data.repo,
  );
  const look = () => {
    const { repo } = props.data;
    return act.run('look', () => changeHere(repo, 'POST', '/history'));
  };
  return (
    <Part title={t.history} about={t.historyAbout}>
      <Show
        when={now().ended_at}
        fallback={
          <Show when={!now().looking && !now().failed}>
            <p>{t.notLooked}</p>
          </Show>
        }
      >
        {(ended) => (
          <Show when={now().largest.length > 0} fallback={<p>{t.noHistory}</p>}>
            <p>
              {t.lookedAt({
                count: now().files,
                size: sizeInWords(now().bytes),
                time: () => <Time at={ended()} />,
              })}
            </p>
            <Shortened all={now().largest} key={(file) => file.id}>
              {(file) => (
                <>
                  <div class="thing">
                    <Show when={file.path} fallback={<span class="muted">{t.noPath}</span>}>
                      {(path) => <code>{path()}</code>}
                    </Show>
                  </div>
                  <span class="num large-size">{sizeInWords(file.size)}</span>
                </>
              )}
            </Shortened>
          </Show>
        )}
      </Show>
      <div role="status">
        <Show when={now().looking}>
          <p class="notice wait">{t.lookingNow}</p>
        </Show>
        <Show when={now().failed && !now().looking}>
          <p>{t.lookFailed}</p>
        </Show>
      </div>
      <FormError text={act.error()} />
      <Show when={!now().looking}>
        <ActButton busy={act.busy('look')} onClick={() => void look()}>
          {now().ended_at ? t.lookAgain : t.look}
        </ActButton>
      </Show>
      <Rewriting data={props.data} />
    </Part>
  );
}

/** Taking files out of history is for people who have agreed on it, never for the server. */
function Rewriting(props: { data: LargeFilesData }) {
  const pattern = () => {
    const [ending] = props.data.history.largest.flatMap(
      ({ path }) => /\.[A-Za-z0-9]+$/.exec(path ?? '') ?? [],
    );
    return `*${ending ?? '.psd'}`;
  };
  const commands = () => {
    const { repo } = props.data;
    return [
      `git clone --bare ${repo.clone_http} ${repo.name}.git`,
      `cd ${repo.name}.git`,
      `git lfs migrate import --everything --include='${pattern()}'`,
      'git lfs push --all origin',
      FORCE,
      'git push --force --tags',
    ].join('\n');
  };
  return (
    <details class="more">
      <summary>{t.rewrite}</summary>
      <div class="stack prose">
        <p>{t.rewriteAbout}</p>
        <p>{t.rewriteHow({ pattern: () => <code>{pattern()}</code> })}</p>
        <Command text={commands()} />
        <p>{t.rewriteAfter({ command: () => <code>{FORCE}</code> })}</p>
      </div>
    </details>
  );
}
