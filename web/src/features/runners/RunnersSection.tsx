import { useLocation } from '@solidjs/router';
import { createSignal, For, onCleanup, onSettled, Show } from 'solid-js';
import * as t from '#texts/runners';
import { change } from '../../api/page';
import { readText } from '../../api/session';
import type { Machine, Machines, Queue, RunnersData } from '../../api/shapes-actions';
import { clockTime, listInWords } from '../../app/language';
import { CopyButton } from '../../design/CopyButton';
import { FormError } from '../../design/Field';
import { Icon, State } from '../../design/Icon';
import { inText, Name } from '../../design/Name';
import { Time } from '../../design/Time';
import { useLookingAgain } from '../actions/look-again';
import { jobAddress } from '../actions/places';
import { placeOf, type Place } from '../actions/settings-place';
import { createAct } from '../settings/act';
import { ActButton, Confirm, NotOffered, Part } from '../settings/parts';
import {
  buildAddCommand,
  defaultSetupValues,
  firstErrorField,
  hasErrors,
  isAdvancedField,
  validateSetup,
  type SetupValues,
} from './command';
import { ChangeRunner, LetIn } from './RunnerForms';
import { Usage } from './Usage';
import { SetupOptions } from './SetupOptions';
import './runners.css';

/** The machines that do the jobs of Actions: which there are, which ask to become one, and how to add one. */
export default function RunnersSection(props: { data: RunnersData }) {
  const location = useLocation();
  const { run, busy, error } = createAct();
  const [changing, setChanging] = createSignal<Machine>();
  const [removing, setRemoving] = createSignal<Machine>();
  const [admitting, setAdmitting] = createSignal<Machine>();
  const place = () => placeOf(props.data);
  const all = () => props.data.machines.list;
  const waiting = () => all().filter(({ state, own }) => own && state === 'waiting');
  const known = () => all().filter(({ state }) => state !== 'waiting');
  const isArchived = () => props.data.page === 'settings' && props.data.repo.archived;
  // A machine that somebody sets up right now appears by itself, and so does what waits.
  useLookingAgain(
    () => location.pathname + location.search,
    () => 30_000,
  );

  const send = (key: string, method: 'POST' | 'PATCH', path: string, body: object, done: string) =>
    run(key, () => changeRunner(method, path, body), done);
  const pause = ({ id, name, is_paused }: Machine) =>
    send(
      `pause ${id}`,
      'PATCH',
      `${place().runners}/${id}`,
      { is_paused: !is_paused },
      is_paused ? t.goesOn({ name: inText(name) }) : t.isPaused({ name: inText(name) }),
    );
  const refuse = ({ id, name }: Machine) =>
    send(
      `refuse ${id}`,
      'POST',
      `${place().runners}/${id}/refuse`,
      {},
      t.isRefused({ name: inText(name) }),
    );

  return (
    <>
      <FormError text={error()} />
      <Show when={waiting().length > 0}>
        <Part title={t.asking} about={t.askingAbout}>
          <ul class="sheet rows things">
            <For each={waiting()} keyed={(one) => one.id}>
              {(one) => (
                <li>
                  <Icon name="wait" />
                  <div class="thing">
                    <span class="thing-name">
                      <Name of={one().name} />
                    </span>
                    <From of={one()} />
                    <span class="muted">
                      {t.askedAt({ time: () => <Time at={one().created_at} /> })}
                    </span>
                    <Labels of={one()} />
                  </div>
                  <div class="thing-ends">
                    <ActButton
                      label={t.letInOne({ name: inText(one().name) })}
                      onClick={() => setAdmitting(one())}
                    >
                      {t.letIn}
                    </ActButton>
                    <ActButton
                      busy={busy(`refuse ${one().id}`)}
                      label={t.refuseOne({ name: inText(one().name) })}
                      onClick={() => void refuse(one())}
                    >
                      {t.refuse}
                    </ActButton>
                  </div>
                </li>
              )}
            </For>
          </ul>
        </Part>
      </Show>
      <Part
        title={t.machines}
        about={
          <>
            {aboutIn(props.data.page)}{' '}
            <Show when={!isArchived() && known().length > 0}>
              <a href="#add-runner">{t.add}</a>
            </Show>
          </>
        }
      >
        <Show when={known().length > 0} fallback={<p class="muted">{t.none}</p>}>
          <ul class="sheet rows things">
            <For each={known()} keyed={(one) => one.id}>
              {(one) => (
                <MachineRow
                  of={one()}
                  version={props.data.machines.version}
                  isPausing={busy(`pause ${one().id}`)}
                  onPause={() => void pause(one())}
                  onChange={() => setChanging(one())}
                  onLetIn={() => setAdmitting(one())}
                  onRemove={() => setRemoving(one())}
                />
              )}
            </For>
          </ul>
        </Show>
        <Show when={props.data.machines.more}>
          <p class="muted">{t.more({ address: () => <code>{place().runners}</code> })}</p>
        </Show>
      </Part>
      <Show when={props.data.queue}>{(queue) => <Queued queue={queue()} />}</Show>
      <Part
        id="add-runner"
        title={t.add}
        about={t.addAbout({ version: props.data.machines.version })}
      >
        <Show when={!isArchived()} fallback={<NotOffered>{t.archived}</NotOffered>}>
          <Add place={place()} machines={props.data.machines} />
        </Show>
      </Part>
      <Show when={changing()} keyed>
        {(one) => <ChangeRunner of={one} place={place()} onClose={() => setChanging(undefined)} />}
      </Show>
      <Show when={admitting()} keyed>
        {(one) => <LetIn of={one} place={place()} onClose={() => setAdmitting(undefined)} />}
      </Show>
      <Show when={removing()} keyed>
        {(one) => (
          <Confirm
            title={t.removeTitle({ name: inText(one.name) })}
            action={t.removeIt}
            act={() => changeRunner('DELETE', `${place().runners}/${one.id}`)}
            done={t.isRemoved({ name: inText(one.name) })}
            onClose={() => setRemoving(undefined)}
          >
            <p>{t.removeAbout({ command: () => <code>{REMOVE}</code> })}</p>
          </Confirm>
        )}
      </Show>
    </>
  );
}

/** What waits in a repository depends on its runners, so every page is asked again. */
export const changeRunner = (method: 'POST' | 'PATCH' | 'DELETE', path: string, body?: object) =>
  change(method, path, body, { forget: [''] });

const aboutIn = (page: RunnersData['page']) =>
  ({
    settings: t.aboutRepository,
    'organisation-settings': t.aboutOrganisation,
    'account-settings': t.aboutAccount,
    admin: t.aboutServer,
  })[page];

/** What a machine says of itself, and from where it said it. Only the address is known for sure. */
function From(props: { of: Machine }) {
  return (
    <Show when={props.of.address}>
      <span>
        <Show
          when={props.of.tailnet_name}
          fallback={t.from({ address: () => <code>{props.of.address}</code> })}
        >
          {(name) =>
            t.fromTailnet({
              address: () => <code>{props.of.address}</code>,
              name: () => <code>{name()}</code>,
            })
          }
        </Show>
      </span>
    </Show>
  );
}

function Labels(props: { of: Machine }) {
  return (
    <Show when={props.of.labels.length > 0}>
      <ul class="runner-labels" aria-label={t.labels}>
        <For each={props.of.labels}>
          {(label) => (
            <li class="label">
              <Name of={label} />
            </li>
          )}
        </For>
      </ul>
    </Show>
  );
}

function MachineRow(props: {
  of: Machine;
  version: string;
  isPausing: boolean;
  onPause: () => void;
  onChange: () => void;
  onLetIn: () => void;
  onRemove: () => void;
}) {
  const one = () => props.of;
  const isOld = () => one().version !== '' && one().version !== props.version;
  const machine = () =>
    [one().system, architecture(one().processor), one().version].filter(Boolean).join(' · ');
  return (
    <li>
      <div class="thing">
        <span class="thing-name">
          <Name of={one().name} />
          <Show when={!one().takes_outside}>
            <span class="label">{t.notOutside}</span>
          </Show>
        </span>
        <Show when={one().description}>
          <span dir="auto">{one().description}</span>
        </Show>
        <span class="runner-state">
          <Stands of={one()} />
        </span>
        <Show when={machine()}>
          <span class="muted">
            <bdi>{machine()}</bdi>
          </span>
        </Show>
        <Show when={isOld()}>
          <span class="muted">{t.otherVersion({ version: props.version })}</span>
        </Show>
        <Show when={one().serves}>
          {(name) => <span class="muted">{t.serves({ name: () => <bdi>{name()}</bdi> })}</span>}
        </Show>
        <Show when={!one().own && !one().serves}>
          <span class="muted">{t.servesAll}</span>
        </Show>
        <Labels of={one()} />
      </div>
      <Show when={one().own}>
        <div class="thing-ends">
          <Show
            when={one().state === 'approved'}
            fallback={
              <ActButton
                label={t.letInOne({ name: inText(one().name) })}
                onClick={() => props.onLetIn()}
              >
                {t.letIn}
              </ActButton>
            }
          >
            <ActButton
              busy={props.isPausing}
              label={(one().is_paused ? t.goOnOne : t.pauseOne)({ name: inText(one().name) })}
              onClick={() => props.onPause()}
            >
              {one().is_paused ? t.goOn : t.pause}
            </ActButton>
            <button
              class="icon-button"
              type="button"
              aria-label={t.changeOne({ name: inText(one().name) })}
              title={t.changeOne({ name: inText(one().name) })}
              onClick={() => props.onChange()}
            >
              <Icon name="gear" />
            </button>
          </Show>
          <button
            class="icon-button"
            type="button"
            aria-label={t.removeOne({ name: inText(one().name) })}
            title={t.removeOne({ name: inText(one().name) })}
            onClick={() => props.onRemove()}
          >
            <Icon name="bin" />
          </button>
        </div>
      </Show>
      <Show when={one().own && one().state === 'approved'}>
        <Show
          when={one().resources}
          fallback={
            <Show when={one().is_online}>
              <span class="muted">{t.noSample}</span>
            </Show>
          }
        >
          {(info) => <Usage of={info()} />}
        </Show>
      </Show>
    </li>
  );
}

/** How a machine stands: what keeps it from work comes first. */
function Stands(props: { of: Machine }) {
  const one = () => props.of;
  const seen = () => one().last_seen_at;
  const full = () => one().jobs >= (one().resources?.slots ?? Infinity);
  return (
    <Show when={one().state === 'approved'} fallback={<State name="failed" word={t.wasRefused} />}>
      <Show
        when={!one().is_paused}
        fallback={
          <span class="state">
            <Icon name="wait" />
            {t.paused}
          </span>
        }
      >
        <Show
          when={one().is_online}
          fallback={<State name="skipped" word={seen() ? t.offline : t.neverSeen} />}
        >
          <State name={one().jobs > 0 ? 'running' : 'passed'} word={full() ? t.full : t.online} />
        </Show>
      </Show>
      <Show
        when={one().resources}
        fallback={
          <Show when={one().jobs > 0}>
            <span>{t.hasJobs({ count: one().jobs })}</span>
          </Show>
        }
      >
        {(info) => <span>{t.jobSlots({ used: one().jobs, total: info().slots })}</span>}
      </Show>
      <Show when={one().sampled_at}>
        {(at) => <span class="muted">{t.sampled({ time: () => <Time at={at()} /> })}</span>}
      </Show>
      <Show when={!one().is_online && seen()}>
        {(at) => <span class="muted">{t.lastSeen({ time: () => <Time at={at()} /> })}</span>}
      </Show>
    </Show>
  );
}

/** Assumes blood-source is installed on PATH; standalone installs use <data-dir>/program/blood-source. */
const REMOVE = 'sudo blood-source runner remove';

function architecture(target: string) {
  if (target === 'linux-x64' || target === 'x86_64') return 'x86-64';
  if (target === 'linux-arm64' || target === 'aarch64') return 'ARM64';
  return target;
}

interface SetupCode {
  token: string;
  expires: number;
}

/** Paste the code at the prompt so it stays out of shell history and process lists. */
function Add(props: { place: Place; machines: Machines }) {
  const { run, busy, error } = createAct();
  const [values, setValues] = createSignal<SetupValues>(defaultSetupValues('add'));
  const [advancedOpen, setAdvancedOpen] = createSignal(false);
  const [showErrors, setShowErrors] = createSignal(false);
  const [code, setCode] = createSignal<SetupCode>();
  const [expired, setExpired] = createSignal(false);
  const [custom, setCustom] = createSignal(false);
  const [local, setLocal] = createSignal(false);
  const targets = () =>
    props.machines.has_release_key ? ['linux-x64', 'linux-arm64'] : props.machines.targets;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let closed = false;
  onCleanup(() => {
    closed = true;
    clearTimeout(timer);
  });
  const dismiss = () => {
    clearTimeout(timer);
    setCode(undefined);
  };
  let optionsRoot: HTMLDivElement | undefined;

  const errors = () => validateSetup(values(), 'add');
  const invalid = () => hasErrors(errors());
  const command = () =>
    buildAddCommand(
      props.machines.site ?? window.location.origin,
      props.machines.has_release_key,
      values(),
      local() || !targets().length,
    );

  const make = () => {
    const first = firstErrorField(errors());
    if (first) {
      setShowErrors(true);
      setCustom(true);
      if (isAdvancedField(first)) setAdvancedOpen(true);
      queueMicrotask(() => {
        optionsRoot?.querySelector<HTMLElement>(`[data-setup-field="${first}"]`)?.focus();
      });
      return;
    }
    setShowErrors(false);
    const { runners } = props.place;
    return run('code', async () => {
      // Registration codes last an hour. A skewed local clock must not hide a newly issued code.
      const hour = 60 * 60 * 1000;
      const latest = Date.now() + hour;
      const read = (json: unknown) => {
        const expires = Date.parse(readText(json, 'expires_at'));
        return {
          token: readText(json, 'token'),
          expires: expires > Date.now() && expires <= latest ? expires : latest,
        };
      };
      const result = await change('POST', `${runners}/codes`, undefined, { forget: [], read });
      if (closed) return;
      dismiss();
      setExpired(false);
      setCode(result);
      timer = setTimeout(
        () => {
          setCode(undefined);
          setExpired(true);
        },
        Math.max(0, result.expires - Date.now()),
      );
    });
  };

  const formError = () =>
    error() || ((showErrors() || Boolean(code())) && invalid() ? t.fixOptions : undefined);

  return (
    <Show when={command()} fallback={<NotOffered>{t.needHttps}</NotOffered>}>
      <div class="runner-add">
        <Show when={targets().length} fallback={<p>{t.noTarget}</p>}>
          <p>{t.targets({ platforms: listInWords(targets().map(architecture)) })}</p>
          <label class="choice">
            <input
              type="checkbox"
              checked={local()}
              onChange={(e) => setLocal(e.currentTarget.checked)}
            />
            <span>
              <strong>{t.direct}</strong>
              <span class="hint">{t.directHint}</span>
            </span>
          </label>
        </Show>
        <details
          class="runner-advanced"
          open={custom()}
          onToggle={(event) => setCustom(event.currentTarget.open)}
        >
          <summary>{t.customise}</summary>
          <SetupOptions
            mode="add"
            values={values()}
            errors={errors()}
            onChange={setValues}
            advancedOpen={advancedOpen()}
            onAdvancedToggle={setAdvancedOpen}
            refRoot={(element) => (optionsRoot = element)}
          />
        </details>
        <Show when={!custom() && values().resources === 'default' && !values().yes}>
          <p class="muted runner-note">{t.defaults}</p>
        </Show>
        <Show when={code()} keyed>
          {(one) => <Instructions code={one} command={command() ?? ''} hidden={invalid()} />}
        </Show>
        <Show when={expired()}>
          <p role="status">{t.expiredCode}</p>
        </Show>
        <FormError text={formError()} />
        <div class="choices">
          <button
            type="button"
            class={['button', { quiet: Boolean(code()) }]}
            disabled={busy('code')}
            onClick={() => void make()}
          >
            <Icon name={busy('code') ? 'wait' : 'plus'} />
            {code() ? t.anotherCommand : t.showCommand}
          </button>
          <Show when={code()}>
            <ActButton onClick={dismiss}>{t.dismissCode}</ActButton>
          </Show>
        </div>
      </div>
    </Show>
  );
}

function Instructions(props: { code: SetupCode; command: string; hidden: boolean }) {
  let box: HTMLDivElement | undefined;
  onSettled(() => box?.focus());
  return (
    <div
      class={['shown-once', { 'runner-hidden': props.hidden }]}
      ref={(element) => (box = element)}
      tabindex="-1"
      role="group"
      aria-label={t.pasteThis}
    >
      <strong>{t.pasteThis}</strong>
      <div class="shown-once-line">
        <code dir="ltr">{props.command}</code>
        <CopyButton text={props.command} label={t.copyCommand} />
      </div>
      <strong>{t.pasteAbout}</strong>
      <div class="shown-once-line">
        <code dir="ltr">{props.code.token}</code>
        <CopyButton text={props.code.token} label={t.copyCode} />
      </div>
      <p class="runner-note">{t.codeHint({ time: clockTime(props.code.expires) })}</p>
    </div>
  );
}

/** Jobs of all repositories that no machine has taken yet. */
function Queued(props: { queue: Queue }) {
  const items = () => props.queue.items;
  return (
    <Part title={t.queue} about={t.queueAbout}>
      <Show
        when={items().length > 0}
        fallback={
          <p class="email-state">
            <Icon name="check" />
            {t.nothingWaits}
          </p>
        }
      >
        <ul class="sheet rows things">
          <For
            each={items()}
            keyed={(one) => `${one.owner}/${one.repository}/${one.run}/${one.place}`}
          >
            {(one) => (
              <li>
                <Icon name="wait" />
                <div class="thing">
                  <span class="thing-name">
                    <a
                      href={jobAddress(
                        { owner: one().owner, name: one().repository },
                        one().run,
                        one().place,
                      )}
                    >
                      <Name of={one().name} />
                    </a>
                  </span>
                  <span class="muted">
                    <bdi>
                      {one().owner}/{one().repository}
                    </bdi>
                  </span>
                  <span class="muted">
                    {t.waitsSince({ time: () => <Time at={one().since} /> })}
                  </span>
                  <Show when={one().labels.length > 0}>
                    <ul class="runner-labels" aria-label={t.labels}>
                      <For each={one().labels}>
                        {(label) => (
                          <li class="label">
                            <Name of={label} />
                          </li>
                        )}
                      </For>
                    </ul>
                  </Show>
                </div>
              </li>
            )}
          </For>
        </ul>
        <Show when={props.queue.total > items().length}>
          <p class="muted">{t.moreWait({ count: props.queue.total - items().length })}</p>
        </Show>
      </Show>
    </Part>
  );
}
