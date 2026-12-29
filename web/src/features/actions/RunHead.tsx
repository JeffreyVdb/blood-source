import type { JSX } from '@solidjs/web';
import { useLocation, useNavigate } from '@solidjs/router';
import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/run';
import * as w from '#texts/actions-words';
import type { Repo } from '../../api/shapes';
import type { Attempt, JobLine, MayAct, RunLine } from '../../api/shapes-actions';
import { change, forgetOnLeaving } from '../../api/page';
import { Heading } from '../../app/Page';
import { withQuery } from '../../app/query';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { Name } from '../../design/Name';
import { Time } from '../../design/Time';
import { mergeAddress } from '../merges/addresses';
import { Person } from '../discussion/Person';
import { createAct } from '../settings/act';
import { ActButton, Confirm } from '../settings/parts';
import { Cause, StateMark } from './parts';
import { actionsAddress, changeRuns, flowName, runAddress, theirs } from './places';
import { lookOfAttempt, lookOfRun, tookInWords } from './words';

interface Data {
  repo: Repo;
  run: RunLine;
  may: MayAct;
  attempt: number;
  /** Only the page of the run has them. */
  attempts?: Attempt[];
}

/** Only a pull request event identifies the merge request behind this run. */
export function BackToChecks(props: { data: Data }) {
  const run = () => props.data.run;
  return (
    <Show when={run().event.startsWith('pull_request') && run().issue}>
      {(number) => (
        <a class="act-back" href={mergeAddress(props.data.repo, number()) + '#checks'}>
          <Icon name="pull" />
          {t.backChecks({ number: String(number()) })}
        </a>
      )}
    </Show>
  );
}

/** What a run is, how it stands, and what can be done with it. On the page of a job, that comes below. */
export function RunHead(props: {
  data: Data;
  now: number;
  job?: JobLine;
  /** What can be done with the job. */
  end?: JSX.Element;
  /** What is known about the job. */
  children?: JSX.Element;
}) {
  const { run: act, busy, error } = createAct();
  const [deleting, setDeleting] = createSignal(false);
  const navigate = useNavigate();
  const repo = () => props.data.repo;
  const run = () => props.data.run;
  const mayWrite = () => props.data.may.change && !repo().archived;
  /** Running again, and deleting. */
  const mayDecide = () => props.data.may.decide && !repo().archived;
  const isDone = () => run().state === 'done';
  const didFail = () => run().result === 'failure' || run().result === 'cancelled';
  const at = () => `${theirs(repo())}/runs/${run().id}`;
  const again = (way: string) => {
    const [here, to] = [repo(), `${at()}/${way}`];
    return act('again', () => changeRuns(here, 'POST', to), t.runsAgain);
  };
  const cancel = () => {
    const [here, to] = [repo(), `${at()}/cancel`];
    return act('cancel', () => changeRuns(here, 'POST', to), t.stops);
  };

  const remove = async () => {
    const list = actionsAddress(repo());
    forgetOnLeaving();
    await change('DELETE', at(), undefined, { forget: [] });
    navigate(list);
  };

  return (
    <header class="act-head">
      <p class="crumbs act-crumbs">
        <a href={actionsAddress(repo())}>{t.actions}</a>
        <span class="crumb-slash">/</span>
        <a href={`${actionsAddress(repo())}?workflow=${encodeURIComponent(run().path)}`}>
          <Name of={flowName(run().workflow, run().path)} />
        </a>
        <Show when={props.job}>
          <span class="crumb-slash">/</span>
          <a
            href={runAddress(
              repo(),
              run().number,
              props.data.attempt < run().attempt ? props.data.attempt : undefined,
            )}
          >
            {t.runNumber({ number: String(run().number) })}
          </a>
        </Show>
        <BackToChecks data={props.data} />
      </p>
      <div class="act-title">
        <Show
          when={props.job}
          fallback={
            <Heading class="page-title">
              <Name of={run().title || flowName(run().workflow, run().path)} />{' '}
              <span class="act-number num">#{run().number}</span>
            </Heading>
          }
        >
          {(job) => (
            <Heading class="page-title">
              <Name of={job().name} />
            </Heading>
          )}
        </Show>
        <Show when={props.job}>
          <div class="act-title-end">{props.end}</div>
        </Show>
        <Show when={(mayWrite() || mayDecide()) && !props.job}>
          <div class="act-title-end">
            <Show when={!isDone() && mayWrite()}>
              <ActButton busy={busy('cancel')} onClick={() => void cancel()}>
                {t.cancel}
              </ActButton>
            </Show>
            <Show when={isDone() && !run().mistake && mayDecide()}>
              <Show
                when={didFail()}
                fallback={
                  <ActButton busy={busy('again')} onClick={() => void again('rerun')}>
                    <Icon name="run" />
                    {t.again}
                  </ActButton>
                }
              >
                <Menu
                  align="end"
                  button={
                    <>
                      <Icon name={busy('again') ? 'wait' : 'run'} />
                      {t.again}
                      <Icon name="down" />
                    </>
                  }
                >
                  {(close) => (
                    <>
                      <button
                        type="button"
                        onClick={() => {
                          close();
                          void again('rerun-failed-jobs');
                        }}
                      >
                        {t.againFailed}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          close();
                          void again('rerun');
                        }}
                      >
                        {t.againAll}
                      </button>
                    </>
                  )}
                </Menu>
              </Show>
            </Show>
            <Show when={isDone() && mayDecide()}>
              <button
                class="icon-button"
                type="button"
                aria-label={t.remove}
                title={t.remove}
                onClick={() => setDeleting(true)}
              >
                <Icon name="bin" />
              </button>
            </Show>
          </div>
        </Show>
      </div>
      {props.children}
      <Show when={!props.job}>
        <div class="act-about act-facts">
          <StateMark look={lookOfRun(run())} />
          <Cause repo={repo()} run={run()} />
          <span>
            <Show when={run().by} fallback={<Time at={run().created_at} />}>
              {(by) =>
                t.byWhen({
                  person: () => <Person of={by()} />,
                  time: () => <Time at={run().created_at} />,
                })
              }
            </Show>
          </span>
          <Show when={tookInWords(run(), props.now)}>
            {(took) => <span class="num">{(isDone() ? t.took : t.takes)({ time: took() })}</span>}
          </Show>
          <Show when={run().approved_by}>
            {(by) => <span>{t.approvedBy({ person: () => <Person of={by()} /> })}</span>}
          </Show>
          <Attempts data={props.data} />
        </div>
      </Show>
      <FormError text={error()} />
      <Show when={props.data.attempt < run().attempt}>
        <p class="notice">
          <Icon name="history" />
          <span>
            {t.olderAttempt({
              number: props.data.attempt,
              link: (words) => <a href={runAddress(repo(), run().number)}>{words}</a>,
            })}
          </span>
        </p>
      </Show>
      <Show when={deleting()}>
        <Confirm
          title={t.removeTitle({ number: String(run().number) })}
          action={t.remove}
          act={remove}
          done={t.removed}
          onClose={() => setDeleting(false)}
        >
          <p>{t.removeAbout}</p>
        </Confirm>
      </Show>
    </header>
  );
}

/** All attempts of a run that ran more than once, the last one first. */
function Attempts(props: { data: Data }) {
  const location = useLocation();
  const all = () => props.data.attempts ?? [];
  return (
    <Show when={all().length > 1}>
      <Menu
        class="as-link act-attempts"
        button={
          <>
            {w.attempt({ number: props.data.attempt })}
            <Icon name="down" />
          </>
        }
      >
        <For each={[...all()].reverse()} keyed={(one) => one.attempt}>
          {(one) => (
            <a
              class="pick"
              href={withQuery(location, {
                attempt:
                  one().attempt === props.data.run.attempt ? undefined : String(one().attempt),
              })}
              aria-current={one().attempt === props.data.attempt ? 'true' : undefined}
            >
              {w.attempt({ number: one().attempt })}
              <StateMark look={lookOfAttempt(one())} />
            </a>
          )}
        </For>
      </Menu>
    </Show>
  );
}
