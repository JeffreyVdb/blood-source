import type { JSX } from '@solidjs/web';
import { createSignal, For, Show } from 'solid-js';
import * as fields from '#texts/fields';
import * as settings from '#texts/settings';
import * as t from '#texts/time-spent';
import type { Repo } from '../../api/shapes';
import type { SpentTime } from '../../api/shapes-issues';
import { repoAddress } from '../../app/addresses';
import { duration } from '../../app/duration';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { Time } from '../../design/Time';
import { createAct, finishPanel } from '../settings/act';
import { changeIn, forgejo } from './api';
import { readDuration, typedDuration } from './duration';
import { Fact } from './Facts';
import { Person } from './Person';
import { WritingIcon } from './WritingIcon';

/** How long people worked on an issue or merge request, how long it should take, and one's own stopwatch. */
export function TimeSpent(props: {
  repo: Repo;
  number: number;
  time: SpentTime | null;
  /** Whether somebody may change the estimate. */
  manage: boolean;
}) {
  const { attempt, busy, pending, error } = createAct();
  const [panel, setPanel] = createSignal<string>();
  const [at, setAt] = createSignal('');
  const change = (
    key: string,
    method: 'POST' | 'DELETE' | 'PATCH',
    path: string,
    body?: object,
  ) => {
    setAt(key);
    const { repo, number } = props;
    return attempt(key, () =>
      changeIn(repo, method, `${forgejo(repo)}/issues/${number}${path}`, body),
    );
  };
  const spend = (seconds: number, day: string) => {
    // Noon of a day is that day for everybody. Today it is now, which the server knows best.
    const created = day && day !== today() ? { created: `${day}T12:00:00Z` } : {};
    return change('spent', 'POST', '/times', { time: seconds, ...created });
  };
  const estimate = (seconds: number) => change('estimate', 'PATCH', '', { time_estimate: seconds });

  return (
    <Show when={props.time}>
      {(time) => (
        <dl class="issue-facts more-facts">
          <Fact
            name={t.spent}
            shown={time().may || time().total > 0}
            busy={busy('spent') || busy('watch')}
            error={
              (panel() !== 'spent' && at() === 'spent') || at() === 'watch' ? error() : undefined
            }
            chooser={
              <Show when={time().may}>
                <Asking
                  id="time-spent"
                  label={t.addTime}
                  icon={<Icon name="plus" />}
                  name={t.howLong}
                  send={t.add}
                  day
                  pending={pending()}
                  error={panel() === 'spent' && at() === 'spent' ? error() : undefined}
                  onToggle={(open) => setPanel(open ? 'spent' : undefined)}
                  onSend={spend}
                />
              </Show>
            }
          >
            <Show when={time().total > 0} fallback={<span class="muted">{t.none}</span>}>
              <Entries
                time={time()}
                pending={pending()}
                onRemove={(id) => void change('spent', 'DELETE', `/times/${id}`)}
              />
            </Show>
            <Show when={time().may}>
              <Stopwatch
                watch={time().stopwatch}
                busy={pending()}
                onTurn={(to) => {
                  // It could have been started anew since this page was made.
                  const which = to === 'start' ? '' : `?began=${time().stopwatch!.began}`;
                  const method = to === 'delete' ? 'DELETE' : 'POST';
                  void change('watch', method, `/stopwatch/${to}${which}`);
                }}
              />
            </Show>
          </Fact>
          <Fact
            name={t.estimate}
            shown={props.manage || time().estimate > 0}
            busy={busy('estimate')}
            error={panel() !== 'estimate' && at() === 'estimate' ? error() : undefined}
            chooser={
              <Show when={props.manage}>
                <Asking
                  id="time-estimate"
                  label={t.changeEstimate}
                  icon={<WritingIcon name="pencil" />}
                  name={t.howLongWill}
                  value={time().estimate}
                  send={settings.save}
                  pending={pending()}
                  error={panel() === 'estimate' && at() === 'estimate' ? error() : undefined}
                  onToggle={(open) => setPanel(open ? 'estimate' : undefined)}
                  onSend={estimate}
                  onNone={time().estimate > 0 ? () => estimate(0) : undefined}
                />
              </Show>
            }
          >
            <Show when={time().estimate > 0} fallback={<span class="muted">{t.none}</span>}>
              <span class="num">{duration(time().estimate)}</span>
            </Show>
          </Fact>
        </dl>
      )}
    </Show>
  );
}

const two = (value: number) => String(value).padStart(2, '0');
/** The day on the clock of whoever looks, as a field for days has it. */
const today = () => {
  const now = new Date();
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
};

/** The sum, who spent how much of it if there are several, and behind a button each entry. */
function Entries(props: { time: SpentTime; pending: boolean; onRemove: (id: number) => void }) {
  return (
    <>
      <Menu
        kind="panel"
        disabled={props.pending}
        class="as-link num"
        label={t.showEntries({ time: duration(props.time.total) })}
        title={t.showEntries({ time: duration(props.time.total) })}
        button={duration(props.time.total)}
      >
        {(close) => (
          <>
            <ul class="time-entries">
              <For each={props.time.entries} keyed={(one) => one.id}>
                {(one) => (
                  <li>
                    <Person of={one().person} cell />
                    <span class="num">{duration(one().seconds)}</span>
                    <span class="muted">
                      <Time at={one().at} />
                    </span>
                    <Show when={one().may_remove} fallback={<span />}>
                      <button
                        class="icon-button"
                        type="button"
                        disabled={props.pending}
                        aria-label={t.remove({
                          time: duration(one().seconds),
                          name: one().person.name,
                        })}
                        title={t.remove({ time: duration(one().seconds), name: one().person.name })}
                        onClick={() => {
                          const { id } = one();
                          close();
                          props.onRemove(id);
                        }}
                      >
                        <Icon name="bin" />
                      </button>
                    </Show>
                  </li>
                )}
              </For>
            </ul>
            <Show when={props.time.entries.length === 50}>
              <p class="hint">{t.onlyLast}</p>
            </Show>
          </>
        )}
      </Menu>
      <Show when={props.time.shares.length > 1}>
        <ul class="time-shares">
          <For each={props.time.shares}>
            {(share) => (
              <li>
                <Person of={share.person} cell />
                <span class="num">{duration(share.seconds)}</span>
              </li>
            )}
          </For>
        </ul>
      </Show>
    </>
  );
}

function Stopwatch(props: {
  watch: SpentTime['stopwatch'];
  busy: boolean;
  onTurn: (to: 'start' | 'stop' | 'delete') => void;
}) {
  const elsewhere = () => props.watch?.elsewhere;
  return (
    <div class="stopwatch">
      <Show
        when={props.watch && !elsewhere()}
        fallback={
          <>
            <button
              class="button small quiet"
              type="button"
              disabled={props.busy}
              onClick={() => props.onTurn('start')}
            >
              <Icon name="play" />
              {t.start}
            </button>
            <Show when={elsewhere()}>
              {(other) => (
                <p class="hint">
                  {t.runsElsewhere({
                    issue: () => (
                      <a
                        href={`${repoAddress({ owner: other().owner, name: other().repository })}/${other().merge ? 'pulls' : 'issues'}/${other().number}`}
                      >
                        <bdi>{other().title}</bdi>
                      </a>
                    ),
                  })}
                </p>
              )}
            </Show>
          </>
        }
      >
        <p>{t.runs({ time: () => <Time at={props.watch!.started_at} /> })}</p>
        <button
          class="button small"
          type="button"
          disabled={props.busy}
          onClick={() => props.onTurn('stop')}
        >
          <Icon name="check" />
          {t.stop}
        </button>
        <button
          class="button small quiet"
          type="button"
          disabled={props.busy}
          onClick={() => props.onTurn('delete')}
        >
          {t.discard}
        </button>
      </Show>
    </div>
  );
}

/** A small form that asks how long something took or will take. */
function Asking(props: {
  id: string;
  label: string;
  icon: JSX.Element;
  name: string;
  send: string;
  value?: number;
  /** Whether it asks for the day too. */
  day?: boolean;
  pending: boolean;
  error?: string;
  onToggle: (open: boolean) => void;
  onSend: (seconds: number, day: string) => Promise<boolean>;
  onNone?: () => Promise<boolean>;
}) {
  const [wrong, setWrong] = createSignal(false);
  return (
    <Menu
      kind="panel"
      disabled={props.pending}
      class="icon-button"
      align="end"
      label={props.label}
      title={props.label}
      button={props.icon}
      onToggle={(open) => {
        props.onToggle(open);
        setWrong(false);
      }}
    >
      {(close) => (
        <form
          class="form"
          novalidate
          onSubmit={(event) => {
            event.preventDefault();
            if (props.pending) return;
            const form = event.currentTarget;
            const values = new FormData(form);
            const typed = values.get(props.id);
            const day = values.get(`${props.id}-day`);
            const seconds = readDuration(typeof typed === 'string' ? typed : '');
            setWrong(seconds === undefined);
            if (seconds === undefined) return;
            void finishPanel(
              form,
              close,
              props.onSend(seconds, typeof day === 'string' ? day : ''),
            );
          }}
        >
          <div class="field">
            <label for={props.id}>{props.name}</label>
            <input
              class="input"
              id={props.id}
              name={props.id}
              type="text"
              readonly={props.pending}
              autocomplete="off"
              autocapitalize="none"
              spellcheck="false"
              defaultValue={props.value ? typedDuration(props.value) : ''}
              aria-invalid={wrong() || props.error ? 'true' : undefined}
              aria-describedby={`${props.id}-note`}
            />
            <p
              role={wrong() || props.error ? 'alert' : undefined}
              class={wrong() || props.error ? 'error' : 'hint'}
              id={`${props.id}-note`}
            >
              {wrong()
                ? t.notATime
                : (props.error ?? t.howLongHint({ code: (words) => <code>{words}</code> }))}
            </p>
          </div>
          <Show when={props.day}>
            <div class="field">
              <label for={`${props.id}-day`}>{t.day}</label>
              <input
                class="input"
                id={`${props.id}-day`}
                name={`${props.id}-day`}
                type="date"
                readonly={props.pending}
                max={today()}
                defaultValue={today()}
              />
            </div>
          </Show>
          <div class="choices">
            <button class="button" type="submit" disabled={props.pending}>
              {props.send}
            </button>
            <Show
              when={props.onNone}
              fallback={
                <button class="button quiet" type="button" disabled={props.pending} onClick={close}>
                  {fields.cancel}
                </button>
              }
            >
              <button
                class="button quiet"
                type="button"
                disabled={props.pending}
                onClick={(event) => {
                  const form = event.currentTarget.form;
                  if (form && props.onNone) {
                    setWrong(false);
                    void finishPanel(form, close, props.onNone());
                  }
                }}
              >
                {t.noEstimate}
              </button>
            </Show>
          </div>
        </form>
      )}
    </Menu>
  );
}
