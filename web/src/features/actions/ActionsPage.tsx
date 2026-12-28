import { useLocation } from '@solidjs/router';
import { createSignal, For, lazy, Loading, Show } from 'solid-js';
import * as t from '#texts/actions';
import * as w from '#texts/actions-words';
import type { ActionsData, ActionsOn, RunLine } from '../../api/shapes-actions';
import type { Repo } from '../../api/shapes';
import { change } from '../../api/page';
import { useActions } from '../../app/actions';
import { repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { withQuery } from '../../app/query';
import { usePage } from '../../app/use-page';
import { Empty } from '../../design/Empty';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { inText, Name, shown } from '../../design/Name';
import { Pages } from '../../design/Pages';
import { RowsShape } from '../../design/Shape';
import { Time } from '../../design/Time';
import { nameOf } from '../discussion/AvatarRow';
import { Pick } from '../explore/Pick';
import { createAct } from '../settings/act';
import { ActButton } from '../settings/parts';
import { useKeptFocus } from './keep-focus';
import { useLookingAgain, useSeconds } from './look-again';
import { Cause, StateMark } from './parts';
import {
  actionsAddress,
  EXAMPLE_FILE,
  fileName,
  flowName,
  runAddress,
  workflowsAddress,
} from './places';
import { eventInWords, lookOfRun, tookInWords } from './words';
import './actions.css';

const StartRun = lazy(() => import('./StartRun'));

/** What narrows the list down, by its name in the address. */
const NARROWS = ['workflow', 'branch', 'event', 'state', 'by'] as const;

/** `/{owner}/{repo}/actions`: what ran, and what runs. */
export default function ActionsPage() {
  const page = usePage<ActionsData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.title} />}>
      {(data) => (
        <Show when={data().on && (data() as ActionsOn)} fallback={<Off repo={data().repo} />}>
          {(on) => <Runs data={on()} />}
        </Show>
      )}
    </Answered>
  );
}

/** Only for those who can switch them on. For all others there is no such page. */
function Off(props: { repo: Repo }) {
  const { run, busy, error } = createAct();
  const switchOn = () => {
    const address = repoAddress(props.repo);
    const body = { has_actions: true };
    return run('on', () => change('PATCH', `/api/v1/repos${address}`, body, { forget: [address] }));
  };
  return (
    <Page title={t.title} heading="hidden">
      <Empty title={t.areOff}>
        <p class="prose">{t.whatTheyDo}</p>
        <Show when={!props.repo.archived} fallback={<p class="prose">{t.archived}</p>}>
          <button
            class="button"
            type="button"
            aria-busy={busy('on') ? 'true' : 'false'}
            onClick={() => void switchOn()}
          >
            <Show when={busy('on')}>
              <Icon name="wait" />
            </Show>
            {t.switchOn}
          </button>
        </Show>
        <FormError text={error()} />
      </Empty>
    </Page>
  );
}

function Runs(props: { data: ActionsOn }) {
  const location = useLocation();
  const [starting, setStarting] = createSignal(false);
  const repo = () => props.data.repo;
  const asked = () => props.data.asked;
  const isNarrowed = () => NARROWS.some((name) => asked()[name]);
  const isBusy = () => props.data.runs.some(({ state }) => state !== 'done');
  const now = useSeconds(() => props.data.runs.some(({ state }) => state === 'running'));
  useLookingAgain(
    () => location.pathname,
    () => (isBusy() ? 5000 : 30_000),
  );
  let list: HTMLUListElement | undefined;
  let filters: HTMLElement | undefined;
  useKeptFocus(
    () => props.data.runs.map(({ id }) => id),
    () => list,
    () => filters,
  );
  const all = () =>
    withQuery(location, Object.fromEntries([...NARROWS, 'page'].map((name) => [name, undefined])));
  const canStart = () =>
    props.data.may.change && props.data.workflows.length > 0 && !repo().archived;

  useActions(() => {
    if (!canStart()) return [];
    const group = `${repo().owner}/${repo().name}`;
    return [{ words: t.start, group, icon: 'play', keys: 'n', run: () => setStarting(true) }];
  });

  return (
    <Page title={t.title} heading="hidden">
      <Show
        when={props.data.total > 0 || isNarrowed() || props.data.at > 1}
        fallback={<None data={props.data} start={canStart() && (() => setStarting(true))} />}
      >
        <div class="list-tools">
          <Filters data={props.data} ref={(element) => (filters = element)} />
          <div class="act-tools-end">
            <a class="count-link" href={workflowsAddress(repo())}>
              <Icon name="gear" />
              {t.workflows}
            </a>
            <Show when={canStart()}>
              <button class="button" type="button" onClick={() => setStarting(true)}>
                <Icon name="play" />
                {t.start}
              </button>
            </Show>
          </div>
        </div>
        <Notices data={props.data} />
        <Show when={props.data.nobody}>
          <p class="error">
            <Icon name="issue" />
            {t.nobody({ name: inText(asked().by) })}
          </p>
        </Show>
        <Show
          when={props.data.runs.length > 0}
          fallback={
            <div class="sheet panel nothing-fits">
              <p>{isNarrowed() ? t.nothingFits : t.pastTheEnd}</p>
              <a href={all()}>{t.showAll}</a>
            </div>
          }
        >
          <ul class="sheet rows entries act-runs" aria-label={t.runs} ref={list}>
            <For each={props.data.runs} keyed={(run) => run.id}>
              {(run) => <RunRow repo={repo()} run={run()} now={now()} />}
            </For>
          </ul>
        </Show>
        <Pages
          page={props.data.at}
          more={props.data.at * props.data.size < props.data.total}
          label={t.pages}
        />
      </Show>
      <Loading fallback={null}>
        <Show when={starting()}>
          <StartRun repo={repo()} onClose={() => setStarting(false)} />
        </Show>
      </Loading>
    </Page>
  );
}

function RunRow(props: { repo: Repo; run: RunLine; now: number }) {
  const run = () => props.run;
  const took = () => tookInWords(run(), props.now);
  return (
    <li>
      <StateMark look={lookOfRun(run())} hidden />
      <div class="entry">
        <p class="entry-name">
          <a href={runAddress(props.repo, run().number)}>
            <Name of={run().title || flowName(run().workflow, run().path)} />
          </a>
        </p>
        <p class="act-about">
          <span class="num">#{run().number}</span>
          <Name of={flowName(run().workflow, run().path)} />
          <Cause repo={props.repo} run={run()} />
          <Show when={run().by}>{(by) => <span dir="auto">{nameOf(by())}</span>}</Show>
          <Show when={run().attempt > 1}>
            <span>{w.attempt({ number: run().attempt })}</span>
          </Show>
        </p>
      </div>
      <div class="end act-end">
        <span class="act-word">{lookOfRun(run()).word}</span>
        <span class="num">
          <Show when={took()} fallback={<Time at={run().created_at} />}>
            {(took) => (
              <>
                <Time at={run().created_at} />
                <span class="act-took">{took()}</span>
              </>
            )}
          </Show>
        </span>
      </div>
    </li>
  );
}

const STATES = [
  ['', t.allStates],
  ['approval', w.needsApproval],
  ['waiting', w.waiting],
  ['running', w.running],
  ['success', w.passed],
  ['failure', w.failed],
  ['cancelled', w.cancelled],
  ['skipped', w.skipped],
].map(([value = '', words = '']) => ({ value, words }));

function Filters(props: { data: ActionsOn; ref: (element: HTMLElement) => void }) {
  const asked = () => props.data.asked;
  /** What the address asks for is there to be seen, also if no run has it. */
  const having = (
    every: string,
    value: string,
    options: { value: string; words: string }[],
    words = value,
  ) => {
    const isThere = !value || options.some((option) => option.value === value);
    return [
      { value: '', words: every },
      ...(isThere ? [] : [{ value, words: shown(words) }]),
      ...options,
    ];
  };
  return (
    <div
      class="issue-filters act-filters"
      role="group"
      aria-label={t.filters}
      ref={(element) => props.ref(element)}
    >
      <Pick
        label={t.byWorkflow}
        name="workflow"
        value={asked().workflow}
        options={having(
          t.allWorkflows,
          asked().workflow,
          props.data.workflows.map(({ path, name }) => ({
            value: path,
            words: flowName(name, path),
          })),
          fileName(asked().workflow),
        )}
      />
      <Pick label={t.byState} name="state" value={asked().state} options={STATES} />
      <Pick
        label={t.byBranch}
        name="branch"
        value={asked().branch}
        options={having(
          t.allBranches,
          asked().branch,
          props.data.branches.map((name) => ({ value: name, words: shown(name) })),
        )}
      />
      <Pick
        label={t.byEvent}
        name="event"
        value={asked().event}
        options={having(
          t.allEvents,
          asked().event,
          props.data.events.map((event) => ({ value: event, words: eventInWords(event) })),
          eventInWords(asked().event),
        )}
      />
      <Pick
        label={t.byPerson}
        name="by"
        value={asked().by}
        options={having(
          t.everybody,
          asked().by,
          props.data.people.flatMap((one) =>
            one.account ? [{ value: one.account, words: nameOf(one) }] : [],
          ),
        )}
      />
    </div>
  );
}

/** What keeps runs from going on, for those who can do something about it. */
function Notices(props: { data: ActionsOn }) {
  const repo = () => props.data.repo;
  return (
    <>
      <Show when={props.data.unapproved > 0 && props.data.asked.state !== 'approval'}>
        <div class="notice wait">
          <Icon name="wait" />
          <p>
            {t.unapproved({
              count: props.data.unapproved,
              link: (words) => <a href={`${actionsAddress(repo())}?state=approval`}>{words}</a>,
            })}
          </p>
        </div>
      </Show>
      <Show when={!props.data.runners}>
        <div class="notice wait">
          <Icon name="wait" />
          <p>
            {props.data.may.admin
              ? t.noRunnerAdmin({
                  link: (words) => <a href={`${repoAddress(repo())}/settings/runners`}>{words}</a>,
                })
              : t.noRunner}
          </p>
        </div>
      </Show>
    </>
  );
}

const EXAMPLE = `name: Test
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: make test`;

function None(props: { data: ActionsOn; start: false | (() => void) }) {
  const hasSome = () => props.data.workflows.length > 0;
  return (
    <>
      <Notices data={props.data} />
      <Empty title={t.nothingRan}>
        <p class="prose">
          {hasSome() ? t.nothingRanYet : t.howToBegin({ file: () => <code>{EXAMPLE_FILE}</code> })}
        </p>
        <Show when={!hasSome()}>
          <pre class="act-example" tabindex="0">
            {EXAMPLE}
          </pre>
        </Show>
        <Show when={hasSome()}>
          <div class="choices">
            <Show when={props.start}>
              {(start) => (
                <ActButton onClick={() => start()()}>
                  <Icon name="play" />
                  {t.start}
                </ActButton>
              )}
            </Show>
            <a href={workflowsAddress(props.data.repo)}>{t.seeWorkflows}</a>
          </div>
        </Show>
      </Empty>
    </>
  );
}
