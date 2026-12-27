import { createSignal, Show } from 'solid-js';
import * as t from '#texts/labels';
import type { LabelLine, LabelsData } from '../../api/shapes-issues';
import { useActions } from '../../app/actions';
import { repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Empty } from '../../design/Empty';
import { Icon } from '../../design/Icon';
import { RowsShape } from '../../design/Shape';
import { forgejo } from '../discussion/api';
import { EditLabel, LabelList } from './LabelList';
import './issues.css';

/** `/{owner}/{repo}/labels` */
export default function LabelsPage() {
  const page = usePage<LabelsData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.title} />}>
      {(data) => <Labels data={data()} />}
    </Answered>
  );
}

function Labels(props: { data: LabelsData }) {
  const [isMaking, setMaking] = createSignal(false);
  const home = () => repoAddress(props.data.repo);
  const api = () => `${forgejo(props.data.repo)}/labels`;
  const toIssues = (label: LabelLine) => `${home()}/issues?labels=${label.id}`;
  const may = () => props.data.may.manage;
  useActions(() =>
    may()
      ? [
          {
            words: t.newLabel,
            group: `${props.data.repo.owner}/${props.data.repo.name}`,
            icon: 'plus',
            keys: 'n',
            run: () => setMaking(true),
          },
        ]
      : [],
  );
  const NewLabel = () => (
    <Show when={may()}>
      <button class="button" type="button" onClick={() => setMaking(true)}>
        <Icon name="plus" />
        {t.newLabel}
      </button>
    </Show>
  );
  return (
    <Page title={t.title}>
      <div class="list-tools">
        <a class="way-back" href={`${home()}/issues`}>
          {t.backToIssues}
        </a>
        <Show when={props.data.labels.length > 0}>
          <span class="tools-end">
            <NewLabel />
          </span>
        </Show>
      </div>
      <Show
        when={props.data.labels.length > 0}
        fallback={
          <Empty title={t.noLabels}>
            <p class="prose">{t.noLabelsAbout}</p>
            <NewLabel />
          </Empty>
        }
      >
        <LabelList
          labels={props.data.labels}
          may={may()}
          api={api()}
          forget={[home(), '/issues']}
          toIssues={toIssues}
          label={t.title}
        />
      </Show>
      <Show when={props.data.shared.length > 0}>
        <section class="stack" aria-labelledby="shared">
          <h2 class="title" id="shared">
            {t.shared({ organisation: props.data.owner })}
          </h2>
          <p class="muted prose">{t.sharedAbout}</p>
          <LabelList
            labels={props.data.shared}
            may={false}
            api=""
            forget={[]}
            toIssues={toIssues}
            label={t.shared({ organisation: props.data.owner })}
          />
        </section>
      </Show>
      <Show when={isMaking()}>
        <EditLabel api={api()} forget={[home(), '/issues']} onClose={() => setMaking(false)} />
      </Show>
    </Page>
  );
}
