import { createSignal, createUniqueId, flush, For, onSettled, Show } from 'solid-js';
import * as t from '#texts/background-work';
import { BASE, change, forget } from '../../api/page';
import type { Schedule, Task, TaskPlace, TasksData, Worker } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { FormError } from '../../design/Field';
import { Icon, State } from '../../design/Icon';
import { Time } from '../../design/Time';
import { createAct, keepPlace } from '../settings/act';
import { ActButton, Part } from '../settings/parts';
import { ADMIN, More, States } from './parts';
import { kindInWords, minutesOf } from './task-kinds';
import './tasks.css';

const HERE = `${ADMIN}/tasks`;

/** How often to look again: while something runs or is about to, and otherwise. */
const SOON_MS = 2_000;
const LATER_MS = 20_000;

const [now, setNow] = createSignal(Date.now());
const isDue = (at: string) => Date.parse(at) <= now();

export default function TasksSection(props: { data: TasksData }) {
  const act = createAct();
  lookAgain(props);

  const begin = (key: string, path: string) =>
    act.run(
      key,
      () => change('POST', `${BASE}/admin/${path}/run`, undefined, { forget: [HERE] }),
      t.begins,
    );

  return (
    <>
      <FormError text={act.error()} />
      <Part title={t.tasks} about={t.tasksAbout}>
        <Tasks
          data={props.data}
          busy={(task) => act.busy(`task ${task.id}`)}
          run={(task) => void begin(`task ${task.id}`, `tasks/${task.id}`)}
        />
      </Part>
      <Part title={t.repeats} about={t.repeatsAbout}>
        <Show
          when={props.data.schedules.length > 0}
          fallback={<p class="muted">{t.nothingRepeats}</p>}
        >
          <ul class="sheet rows things tasks">
            <For each={props.data.schedules} keyed={(schedule) => schedule.kind}>
              {(schedule) => (
                <ScheduleRow
                  schedule={schedule()}
                  busy={act.busy(`schedule ${schedule().kind}`)}
                  run={() => {
                    const { kind } = schedule();
                    const path = `schedules/${encodeURIComponent(kind)}`;
                    void begin(`schedule ${kind}`, path);
                  }}
                />
              )}
            </For>
          </ul>
        </Show>
      </Part>
      <Part title={t.worker} about={t.workerAbout}>
        <WorkerNow worker={props.data.worker} />
      </Part>
    </>
  );
}

const WHOSE = {
  service: t.workerService,
  server: t.workerServer,
  none: t.workerNone,
};

/** Whether somebody does the long work, what it is now, and whose worker that is. */
function WorkerNow(props: { worker: Worker }) {
  const doing = () => {
    const job = props.worker.doing;
    if (!job) return undefined;
    const time = () => <Time at={job.since} />;
    const place = job.repository;
    // The only kind so far. Another one, such as that of a newer server, has no words here.
    if (job.kind !== 'pack' || !place) return t.workerBusy({ time });
    const repository = () => (
      <a href={repoAddress(place)}>
        {place.owner}/{place.name}
      </a>
    );
    return t.workerPacks({ repository, time });
  };
  const state = () => {
    if (props.worker.doing) return <State name="running" word={t.workerWorks} />;
    if (props.worker.waiting > 0) return <Waits />;
    if (props.worker.whose === 'none') return <State name="skipped" word={t.workerAway} />;
    return <State name="passed" word={t.workerReady} />;
  };
  return (
    <ul class="sheet rows things tasks">
      <li>
        <div class="thing">
          <span class="task-state">
            {state()}
            <Show when={doing()}>{(words) => <span>{words()}</span>}</Show>
          </span>
          <span class="muted">{WHOSE[props.worker.whose]}</span>
        </div>
      </li>
    </ul>
  );
}

/** Asks for the page again as long as somebody looks at it, because the server goes on working. */
function lookAgain(props: { data: TasksData }) {
  onSettled(() => {
    let asked = performance.now();
    let isAsking = false;
    const look = async () => {
      if (isAsking || document.visibilityState !== 'visible') return;
      setNow(Date.now());
      const { tasks, counts } = props.data;
      const isBusy =
        counts.running > 0 ||
        props.data.worker.doing !== null ||
        tasks.some((task) => task.state === 'waiting' && isDue(task.due_at));
      if (performance.now() - asked < (isBusy ? SOON_MS : LATER_MS)) return;
      isAsking = true;
      // A task that is done takes its button along. Whoever was there stays in this part of the page.
      const back = document.activeElement?.closest('section') ? keepPlace() : undefined;
      await forget(HERE);
      flush();
      back?.();
      asked = performance.now();
      isAsking = false;
    };
    const timer = setInterval(() => void look(), SOON_MS / 2);
    return () => clearInterval(timer);
  });
}

const NONE = { '': t.nothingWaits, failed: t.nothingFailed, running: t.nothingRuns };

function Tasks(props: {
  data: TasksData;
  busy: (task: Task) => boolean;
  run: (task: Task) => void;
}) {
  const counts = () => props.data.counts;
  const all = () => counts().failed + counts().running + counts().waiting;
  const none = () => {
    const { state, total } = props.data;
    if (total > 0) return t.pastTheEnd;
    if (state === 'waiting') return all() === 0 ? t.nothingWaits : t.noneWaits;
    return NONE[state];
  };
  return (
    <>
      <Show when={counts().failed > 0}>
        <div class="notice fail on-clot">
          <Icon name="issue" />
          <p>
            {t.someFailed({ count: counts().failed })}{' '}
            <Show when={props.data.state !== 'failed' && all() > counts().failed}>
              <a href={`${HERE}?state=failed`}>{t.showFailed}</a>
            </Show>
          </p>
        </div>
      </Show>
      <Show when={all() > 0 || props.data.state}>
        <States
          label={t.whichTasks}
          current={props.data.state}
          states={[
            { state: '', words: t.all, count: all() },
            { state: 'failed', words: t.failed, count: counts().failed },
            { state: 'running', words: t.running, count: counts().running },
            { state: 'waiting', words: t.waiting, count: counts().waiting },
          ]}
        />
      </Show>
      {/* It is always there, so that a screen reader hears when the last task is done. */}
      <div role="status">
        <Show when={props.data.tasks.length === 0}>
          <p class="email-state">
            <Icon name="check" />
            {none()}
          </p>
        </Show>
      </div>
      <Show when={props.data.tasks.length > 0}>
        <ul class="sheet rows things tasks">
          <For each={props.data.tasks} keyed={(task) => task.id}>
            {(task) => (
              <TaskRow
                task={task()}
                place={props.data.places.find((place) => place.task === task().id)}
                busy={props.busy(task())}
                run={() => props.run(task())}
              />
            )}
          </For>
        </ul>
      </Show>
      <More data={props.data} />
    </>
  );
}

const Name = (props: { kind: string; id: string }) => (
  <span class="thing-name" id={props.id}>
    {kindInWords(props.kind).name}
  </span>
);

/** What it does and why. A kind without words has only its name. */
const Meaning = (props: { kind: string }) => (
  <Show when={kindInWords(props.kind).about}>
    {(about) => <span class="muted">{about()}</span>}
  </Show>
);

const reason = (text: string) => () => (
  <span class="task-reason" dir="auto">
    {text}
  </span>
);

function TaskRow(props: { task: Task; place?: TaskPlace; busy: boolean; run: () => void }) {
  const again = () => props.task.state === 'failed';
  const [name, about] = [createUniqueId(), createUniqueId()];
  return (
    <li>
      <div class="thing">
        <Name kind={props.task.kind} id={name} />
        <span class="task-state">
          <TaskState task={props.task} />
        </span>
        <Show when={props.task.last_error}>
          {(text) => (
            <span>
              {again()
                ? t.because({ reason: reason(text()) })
                : t.lastTime({ reason: reason(text()) })}
            </span>
          )}
        </Show>
        <Meaning kind={props.task.kind} />
        <span class="muted" id={about}>
          <About task={props.task} place={props.place} />
        </span>
      </div>
      <Show when={props.task.state !== 'running'}>
        <ActButton about={`${name} ${about}`} busy={props.busy} onClick={() => props.run()}>
          {again() ? t.runAgain : t.runNow}
        </ActButton>
      </Show>
    </li>
  );
}

/** What a task is about, as far as it is about a repository. */
function About(props: { task: Task; place?: TaskPlace }) {
  const words = () => {
    const number = props.task.id.toString();
    const { place } = props;
    if (!place) return t.number({ number });
    const address = repoAddress(place);
    const name = `${place.owner}/${place.name}`;
    if (place.number === null)
      return t.aboutRepository({ number, repository: () => <a href={address}>{name}</a> });
    const merge = () => (
      <a href={`${address}/pulls/${place.number}`}>
        {name}#{place.number}
      </a>
    );
    return t.aboutMerge({ number, merge });
  };
  return <>{words()}</>;
}

/** Whether it waits, runs or failed, how often it was tried, and what comes next. */
function TaskState(props: { task: Task }) {
  const waits = () => {
    const { attempts: count, due_at: at } = props.task;
    const time = () => <Time at={at} />;
    if (count === 0) return isDue(at) ? t.firstTryNow : t.firstTry({ time });
    return isDue(at) ? t.nextTryNow({ count }) : t.nextTry({ count, time });
  };
  const details = () => {
    const { state, attempts, failed_at, started_at, due_at } = props.task;
    if (state === 'failed')
      return t.failedAfter({ count: attempts, time: () => <Time at={failed_at ?? due_at} /> });
    if (state === 'waiting') return waits();
    const time = () => <Time at={started_at ?? due_at} />;
    return t.runsSince({ number: Math.max(attempts, 1), time });
  };
  return (
    <>
      <Show when={props.task.state === 'failed'}>
        <State name="failed" word={t.taskFailed} />
      </Show>
      <Show when={props.task.state === 'running'}>
        <State name="running" word={t.taskRuns} />
      </Show>
      <Show when={props.task.state === 'waiting'}>
        <Waits />
      </Show>
      <span>{details()}</span>
      <Show when={props.task.runs_again}>
        <span>{t.runsAgain}</span>
      </Show>
    </>
  );
}

const Waits = () => (
  <span class="state">
    <Icon name="wait" />
    {t.taskWaits}
  </span>
);

function ScheduleRow(props: { schedule: Schedule; busy: boolean; run: () => void }) {
  const name = createUniqueId();
  const last = () => props.schedule.last_finished_at;
  const hasFailed = () => props.schedule.last_result === 'failed';
  return (
    <li>
      <div class="thing">
        <Name kind={props.schedule.kind} id={name} />
        <Show when={props.schedule.state === 'running'}>
          <span class="task-state">
            <State name="running" word={t.taskRuns} />
          </span>
        </Show>
        <Show when={props.schedule.state === 'waiting'}>
          <span class="task-state">
            <Waits />
          </span>
        </Show>
        <span class="task-state">
          <Show when={last()} fallback={<State name="skipped" word={t.neverRan} />}>
            {(at) => (
              <>
                <State
                  name={hasFailed() ? 'failed' : 'passed'}
                  word={hasFailed() ? t.didNotWork : t.worked}
                />
                <span>{t.lastRun({ time: () => <Time at={at()} /> })}</span>
              </>
            )}
          </Show>
        </span>
        <Show when={hasFailed() && props.schedule.last_error}>
          {(text) => <span>{t.because({ reason: reason(text()) })}</span>}
        </Show>
        <span class="task-state">
          <HowOften schedule={props.schedule} />
        </span>
        <Meaning kind={props.schedule.kind} />
      </div>
      <ActButton about={name} busy={props.busy} onClick={() => props.run()}>
        {t.runNow}
      </ActButton>
    </li>
  );
}

function HowOften(props: { schedule: Schedule }) {
  const words = () => {
    const { rule } = props.schedule;
    if (!rule) return t.byHand;
    const minutes = minutesOf(rule);
    if (!minutes) return t.byRule({ rule: () => <code>{rule}</code> });
    return minutes % 60 === 0
      ? t.everyHours({ count: minutes / 60 })
      : t.everyMinutes({ count: minutes });
  };
  return (
    <>
      <span>{words()}</span>
      <Show when={props.schedule.next_at}>
        {(at) => (
          <span>{isDue(at()) ? t.nextRunNow : t.nextRun({ time: () => <Time at={at()} /> })}</span>
        )}
      </Show>
    </>
  );
}
