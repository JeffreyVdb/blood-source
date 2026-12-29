import { useLocation } from '@solidjs/router';
import { For, Show } from 'solid-js';
import * as t from '#texts/run';
import * as l from '#texts/actions-log';
import type { JobData, JobLine } from '../../api/shapes-actions';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { matches } from '../../design/media';
import { Menu } from '../../design/Menu';
import { inText, Name } from '../../design/Name';
import { Rendered } from '../../design/Rendered';
import { RowsShape } from '../../design/Shape';
import { Time } from '../../design/Time';
import { createAct } from '../settings/act';
import { ActButton } from '../settings/parts';
import { inOrder } from './JobRows';
import { LogView } from './LogView';
import { useLookingAgain, useSeconds } from './look-again';
import { StateMark, Waiting } from './parts';
import { changeRuns, jobAddress, ours, runAddress, theirs } from './places';
import { Remarks } from './Remarks';
import { BackToChecks, RunHead } from './RunHead';
import { lookOfJob, reasonInWords, tookInWords } from './words';
import './actions.css';
import './log.css';

const narrow = matches('(max-width:900px)');

/** `/{owner}/{repo}/actions/runs/{number}/jobs/{place}`: one job, and what it said. */
export default function JobPage() {
  const page = usePage<JobData>();
  return (
    <Answered page={page()} waiting={<RowsShape />}>
      {(data) => <Job data={data()} />}
    </Answered>
  );
}

function Job(props: { data: JobData }) {
  const location = useLocation();
  const { run: act, busy, error } = createAct();
  const repo = () => props.data.repo;
  const run = () => props.data.run;
  // The server answers 404 for a job that is not there.
  const job = () => props.data.jobs.find(({ place }) => place === props.data.place)!;
  const isOpen = () => job().state !== 'done';
  const mayWrite = () => props.data.may.change && !repo().archived;
  const mayDecide = () => props.data.may.decide && !repo().archived;
  const now = useSeconds(() => job().state === 'running');
  const attempt = () => (props.data.attempt < run().attempt ? props.data.attempt : undefined);
  useLookingAgain(
    () => location.pathname,
    // Its neighbours go on without it, and only once the run is over can it run again.
    () => (run().state !== 'done' ? 3000 : undefined),
  );
  /** Of which job the lines are, once there can be some. Another attempt has another log. */
  const logOf = () =>
    job().state === 'running' || (props.data.log.lines ?? 0) > 0 ? props.data.log.job : undefined;
  const others = () => inOrder(props.data.jobs).filter(({ job }) => !job.calls);

  const again = () => {
    const [here, at] = [repo(), `${theirs(repo())}/jobs/${job().id}/rerun`];
    return act('again', () => changeRuns(here, 'POST', at), t.runsAgain);
  };
  /** What needs it runs again too, and a job in a workflow that is called runs with all of that call. */
  const againInWords = () => {
    const { jobs } = props.data;
    let top = job();
    for (let up: JobLine | undefined = top; up; up = jobs.find(({ place }) => place === top.parent))
      top = up;
    const isNeeded = jobs.some(({ needs }) => needs.includes(top.place));
    if (top.calls || top !== job()) return isNeeded ? t.againCallNeeded : t.againCall;
    return isNeeded ? t.againNeeded : t.againOne;
  };
  const cancel = () => {
    const here = repo();
    const at = `${ours(here)}/runs/${run().number}/jobs/${job().place}/cancel`;
    return act('cancel', () => changeRuns(here, 'POST', at), t.stops);
  };

  const JobLinks = () => (
    <>
      <a href={runAddress(repo(), run().number, attempt())} class="act-whole">
        <Icon name="run" />
        {t.wholeRun}
      </a>
      <Show when={narrow()}>
        <BackToChecks data={props.data} />
      </Show>
      <For each={others()} keyed={({ job }) => job.place}>
        {(one) => (
          <a
            class="act-switch"
            href={jobAddress(repo(), run().number, one().job.place, attempt())}
            aria-current={one().job.place === props.data.place ? 'page' : undefined}
          >
            <StateMark look={lookOfJob(one().job)} />
            <Name of={one().job.name} />
          </a>
        )}
      </For>
    </>
  );
  const JobMenu = () => (
    <Show when={narrow()}>
      <Menu
        class="button act-switcher"
        button={
          <>
            {t.jobs}
            <Icon name="down" />
          </>
        }
      >
        <JobLinks />
      </Menu>
    </Show>
  );

  const Do = () => (
    <Show when={isOpen() ? mayWrite() : mayDecide()}>
      <Show
        when={isOpen()}
        fallback={
          <Show when={run().state === 'done' && attempt() === undefined}>
            <ActButton busy={busy('again')} onClick={() => void again()}>
              <Icon name="run" />
              {againInWords()}
            </ActButton>
          </Show>
        }
      >
        <Show when={!job().ending}>
          <ActButton busy={busy('cancel')} onClick={() => void cancel()}>
            {t.cancelJob}
          </ActButton>
        </Show>
      </Show>
    </Show>
  );

  return (
    <Page
      title={t.jobTitle({ job: inText(job().name), number: String(run().number) })}
      heading="own"
    >
      <RunHead data={props.data} now={now()} job={job()} end={<Do />}>
        <div class="act-about act-facts">
          <span role="status">
            <StateMark look={lookOfJob(job())} />
          </span>
          <Show when={tookInWords(job(), now())}>
            {(took) => <span class="num">{(isOpen() ? t.takes : t.took)({ time: took() })}</span>}
          </Show>
          <Show when={job().started_at}>{(at) => <Time at={at()} />}</Show>
          <Show when={job().runner}>
            {(name) => <span>{t.on({ runner: () => <Name of={name()} /> })}</span>}
          </Show>
          <Show when={job().kept}>
            <span>{t.kept}</span>
          </Show>
        </div>
      </RunHead>
      <FormError text={error()} />
      <Show when={job().reason}>
        {(reason) => (
          <p class="notice">
            <Icon name="issue" />
            <span dir="auto">{reasonInWords(reason())}</span>
          </p>
        )}
      </Show>
      <Show when={job().wait}>
        {(wait) => (
          <p class="notice wait">
            <Icon name="wait" />
            <span>
              <Waiting
                wait={wait()}
                repo={repo()}
                jobs={props.data.jobs}
                admin={props.data.may.admin}
              />
            </span>
          </p>
        )}
      </Show>
      <div class={{ 'act-beside': !narrow() && others().length > 1 }}>
        <Show when={!narrow() && others().length > 1}>
          <nav class="act-others" aria-label={t.jobs}>
            <JobLinks />
          </nav>
        </Show>
        <Show when={!logOf() || props.data.log.gone_at}>
          <JobMenu />
        </Show>
        <div class="stack">
          <Show when={props.data.remarks.length > 0}>
            <Remarks
              repo={repo()}
              commit={run().commit}
              number={run().number}
              attempt={attempt()}
              remarks={props.data.remarks}
            />
          </Show>
          <Show
            when={!props.data.log.gone_at}
            fallback={<p class="sheet panel">{l.gone({ count: props.data.log_days })}</p>}
          >
            <Show
              when={logOf()}
              keyed
              fallback={
                <Show when={!isOpen()}>
                  <p class="sheet panel">{l.none}</p>
                </Show>
              }
            >
              {(id) => <LogView navigation={<JobMenu />} job={id} data={props.data} now={now()} />}
            </Show>
          </Show>
          <Show when={props.data.summary}>
            <section class="sheet" aria-labelledby="summary">
              <header>
                <h2 id="summary">{t.summary}</h2>
              </header>
              <div class="panel act-summary">
                <Rendered html={props.data.summary} />
              </div>
            </section>
          </Show>
        </div>
      </div>
    </Page>
  );
}
