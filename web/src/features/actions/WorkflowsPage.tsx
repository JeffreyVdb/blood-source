import { createSignal, For, lazy, Loading, Show } from 'solid-js';
import * as t from '#texts/actions';
import type { Workflow, WorkflowsData } from '../../api/shapes-actions';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Empty } from '../../design/Empty';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { inText, Name } from '../../design/Name';
import { RowsShape } from '../../design/Shape';
import { Time } from '../../design/Time';
import { createAct } from '../settings/act';
import { ActButton } from '../settings/parts';
import {
  actionsAddress,
  changeRuns,
  EXAMPLE_FILE,
  FOLDER,
  fileAddress,
  flowName,
  theirs,
} from './places';
import './actions.css';

const StartRun = lazy(() => import('./StartRun'));

/** `/{owner}/{repo}/actions/workflows`: the files that say what runs and when. */
export default function WorkflowsPage() {
  const page = usePage<WorkflowsData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.workflows} rows={4} />}>
      {(data) => <Workflows data={data()} />}
    </Answered>
  );
}

function Workflows(props: { data: WorkflowsData }) {
  const { run, busy, error } = createAct();
  const [starting, setStarting] = createSignal<string>();
  const repo = () => props.data.repo;
  const mayStart = () => props.data.may.change && !repo().archived;
  const maySwitch = () => props.data.may.decide && !repo().archived;

  const turn = ({ path, on, ...flow }: Workflow) => {
    const here = repo();
    const name = inText(flowName(flow.name, path));
    const at = `${theirs(here)}/workflows/${encodeURIComponent(path)}/${on ? 'disable' : 'enable'}`;
    return run(path, () => changeRuns(here, 'PUT', at), on ? t.isOff({ name }) : t.isOn({ name }));
  };

  return (
    <Page title={t.workflows}>
      <p class="prose muted">
        {t.workflowsAbout({
          folder: () => <code>{FOLDER}</code>,
          runs: (words) => <a href={actionsAddress(repo())}>{words}</a>,
        })}
      </p>
      <FormError text={error()} />
      <Show
        when={props.data.workflows.length > 0}
        fallback={
          <Empty title={t.noWorkflows}>
            <p class="prose">{t.howToBegin({ file: () => <code>{EXAMPLE_FILE}</code> })}</p>
          </Empty>
        }
      >
        <ul class="sheet rows things">
          <For each={props.data.workflows} keyed={(flow) => flow.path}>
            {(flow) => (
              <li>
                <div class="thing">
                  <span class="thing-name">
                    <a
                      href={`${actionsAddress(repo())}?workflow=${encodeURIComponent(flow().path)}`}
                    >
                      <Name of={flowName(flow().name, flow().path)} />
                    </a>
                    <Show when={!flow().on}>
                      <span class="label">{t.off}</span>
                    </Show>
                    <Show when={flow().gone}>
                      <span class="label">{t.gone}</span>
                    </Show>
                  </span>
                  <Show
                    when={!flow().gone}
                    fallback={
                      <code class="muted small">
                        <Name of={flow().path} />
                      </code>
                    }
                  >
                    <a class="act-file" href={fileAddress(repo(), flow().path)}>
                      <code>
                        <Name of={flow().path} />
                      </code>
                    </a>
                  </Show>
                  <Show when={flow().mistake}>
                    <p class="error">
                      <Icon name="issue" />
                      <span dir="auto">{t.cannotRun({ why: flow().mistake })}</span>
                    </p>
                  </Show>
                  <Schedules of={flow()} />
                </div>
                <Show when={(mayStart() || maySwitch()) && !flow().gone}>
                  <div class="thing-ends">
                    <Show when={mayStart() && flow().by_hand && flow().on}>
                      <ActButton
                        label={t.startOne({ name: inText(flowName(flow().name, flow().path)) })}
                        onClick={() => setStarting(flow().path)}
                      >
                        <Icon name="play" />
                        {t.start}
                      </ActButton>
                    </Show>
                    <Show when={maySwitch()}>
                      <ActButton
                        busy={busy(flow().path)}
                        label={(flow().on ? t.switchOffOne : t.switchOnOne)({
                          name: inText(flowName(flow().name, flow().path)),
                        })}
                        onClick={() => void turn(flow())}
                      >
                        {flow().on ? t.switchOff : t.switchOn}
                      </ActButton>
                    </Show>
                  </div>
                </Show>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <Loading fallback={null}>
        <Show when={starting()} keyed>
          {(path) => <StartRun repo={repo()} path={path} onClose={() => setStarting(undefined)} />}
        </Show>
      </Loading>
    </Page>
  );
}

/** When a workflow runs by the clock, and that it does not at the moment. */
function Schedules(props: { of: Workflow }) {
  const rule = (text: string) => () => <code>{text}</code>;
  return (
    <Show when={props.of.schedules.length > 0 && !props.of.gone}>
      <ul class="act-schedules">
        <For each={props.of.schedules}>
          {(one) => (
            <li>
              <Icon name="calendar" />
              <span>
                <Show
                  when={one.next_at}
                  fallback={(props.of.on ? t.paused : t.pausedOff)({
                    rule: rule(one.rule),
                    zone: one.zone,
                  })}
                >
                  {(at) =>
                    t.runsNext({
                      rule: rule(one.rule),
                      zone: one.zone,
                      time: () => <Time at={at()} />,
                    })
                  }
                </Show>
              </span>
            </li>
          )}
        </For>
      </ul>
    </Show>
  );
}
