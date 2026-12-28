import { useLocation } from '@solidjs/router';
import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/run';
import type { Artifact, JobLine, RunData } from '../../api/shapes-actions';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { repoAddress } from '../../app/addresses';
import { sizeInWords } from '../../app/size';
import { usePage } from '../../app/use-page';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { inText, Name } from '../../design/Name';
import { Rendered } from '../../design/Rendered';
import { RowsShape } from '../../design/Shape';
import { Time } from '../../design/Time';
import { createAct } from '../settings/act';
import { Confirm } from '../settings/parts';
import { Approval } from './Approval';
import { JobRows } from './JobRows';
import { useLookingAgain, useSeconds } from './look-again';
import { Waiting } from './parts';
import { changeRuns, theirs } from './places';
import { Remarks } from './Remarks';
import { RunHead } from './RunHead';
import { lookOfRun } from './words';
import './actions.css';

/** `/{owner}/{repo}/actions/runs/{number}`: one run with its jobs and what they left. */
export default function RunPage() {
  const page = usePage<RunData>();
  return (
    <Answered page={page()} waiting={<RowsShape rows={4} />}>
      {(data) => <Run data={data()} />}
    </Answered>
  );
}

function Run(props: { data: RunData }) {
  const location = useLocation();
  const run = () => props.data.run;
  const repo = () => props.data.repo;
  const isOpen = () => run().state !== 'done';
  const now = useSeconds(() => run().state === 'running');
  useLookingAgain(
    () => location.pathname,
    () => (isOpen() ? 3000 : undefined),
  );
  const merge = () =>
    run().issue !== null && run().event.startsWith('pull_request')
      ? `${repoAddress(repo())}/pulls/${run().issue}/files`
      : undefined;

  return (
    <Page
      title={t.runTitle({ number: String(run().number), title: inText(run().title) })}
      heading="own"
    >
      <RunHead data={props.data} now={now()} />
      <p class="sr" role="status">
        {lookOfRun(run()).word}
      </p>
      <Show when={run().mistake}>
        <div class="notice fail on-clot">
          <Icon name="issue" />
          <p dir="auto">{t.mistake({ why: run().mistake })}</p>
        </div>
      </Show>
      <Show when={props.data.wait}>
        {(wait) => (
          <Show
            when={wait().why === 'approval'}
            fallback={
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
            }
          >
            <Approval
              repo={repo()}
              runs={[run()]}
              paths={props.data.touched?.paths ?? null}
              more={props.data.touched?.more ?? 0}
              hidden={props.data.touched?.hidden}
              isUnknown={run().outside && !props.data.touched}
              diff={props.data.touched?.diff}
              may={props.data.may.decide}
              changes={merge()}
            />
          </Show>
        )}
      </Show>
      <Show when={props.data.jobs.length > 0}>
        <JobRows data={props.data} now={now()} />
      </Show>
      <Show when={props.data.remarks.length > 0}>
        <Remarks
          repo={repo()}
          commit={run().commit}
          number={run().number}
          attempt={props.data.attempt < run().attempt ? props.data.attempt : undefined}
          remarks={props.data.remarks}
          jobs={props.data.jobs}
        />
      </Show>
      <Show when={props.data.summaries.length > 0}>
        <Summaries of={props.data.summaries} jobs={props.data.jobs} />
      </Show>
      <Show when={props.data.artifacts.length > 0}>
        <Artifacts data={props.data} />
      </Show>
      <Show when={props.data.log_days > 0}>
        <p class="hint">{t.logsStay({ count: props.data.log_days })}</p>
      </Show>
    </Page>
  );
}

/** What the jobs wrote about themselves, as Markdown that the server has turned into HTML. */
function Summaries(props: { of: RunData['summaries']; jobs: JobLine[] }) {
  const nameOf = (place: number) => props.jobs.find((job) => job.place === place)?.name ?? '';
  return (
    <section class="sheet" aria-labelledby="summary">
      <header>
        <h2 id="summary">{t.summary}</h2>
      </header>
      <For each={props.of} keyed={(one) => one.place}>
        {(one) => (
          <div class="panel act-summary">
            <Show when={props.of.length > 1}>
              <h3 class="muted small">
                <Name of={nameOf(one().place)} />
              </h3>
            </Show>
            <Rendered html={one().html} />
          </div>
        )}
      </For>
    </section>
  );
}

function Artifacts(props: { data: RunData }) {
  const { error } = createAct();
  const [deleting, setDeleting] = createSignal<Artifact>();
  const at = (one: Artifact) => `${theirs(props.data.repo)}/artifacts/${one.id}`;
  const all = () => `${theirs(props.data.repo)}/runs/${props.data.run.id}/artifacts`;
  const mayDelete = () => props.data.may.change && !props.data.repo.archived;
  return (
    <section class="sheet" aria-labelledby="artifacts">
      <header>
        <h2 id="artifacts" tabindex="-1">
          {t.artifacts}
        </h2>
      </header>
      <ul class="rows act-artifacts">
        <For each={props.data.artifacts} keyed={(one) => one.id}>
          {(one) => (
            <li>
              <Icon name="file" />
              <div class="entry">
                <Show
                  when={!one().gone}
                  fallback={
                    <span class="muted">
                      <Name of={one().name} />
                    </span>
                  }
                >
                  <a href={`${at(one())}/zip`} download>
                    <Name of={one().name} />
                  </a>
                </Show>
                <span class="muted small act-about">
                  <span class="num">{sizeInWords(one().size)}</span>
                  <span>
                    <Show when={!one().gone} fallback={t.artifactGone}>
                      {t.staysUntil({ time: () => <Time at={one().expires_at} /> })}
                    </Show>
                  </span>
                </span>
              </div>
              <Show when={mayDelete() && !one().gone}>
                <button
                  class="icon-button end"
                  type="button"
                  aria-label={t.removeOne({ name: inText(one().name) })}
                  title={t.removeOne({ name: inText(one().name) })}
                  onClick={() => setDeleting(one())}
                >
                  <Icon name="bin" />
                </button>
              </Show>
            </li>
          )}
        </For>
      </ul>
      <Show when={props.data.more_artifacts}>
        <p class="tree-cut">
          {t.moreArtifacts({
            address: () => <code>{all()}</code>,
          })}
        </p>
      </Show>
      <FormError text={error()} />
      <Show when={deleting()} keyed>
        {(one) => (
          <Confirm
            title={t.removeOne({ name: inText(one.name) })}
            action={t.removeArtifact}
            act={() => changeRuns(props.data.repo, 'DELETE', at(one))}
            done={t.artifactRemoved}
            onClose={() => setDeleting(undefined)}
          >
            <p>{t.removeArtifactAbout}</p>
          </Confirm>
        )}
      </Show>
    </section>
  );
}
