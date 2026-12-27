import { Show } from 'solid-js';
import * as commits from '#texts/commits';
import * as t from '#texts/one-merge';
import { usePatience } from '../../api/patient';
import type { MergeCommitsData } from '../../api/shapes-merges';
import { Answered } from '../../app/Answered';
import { Awaited } from '../../app/Awaited';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { RowsShape } from '../../design/Shape';
import { CommitRows } from '../commits/CommitRows';
import '../commits/history.css';
import { MergeHead } from './MergeHead';

/** `/{owner}/{repo}/pulls/{number}/commits` */
export default function MergeCommitsPage() {
  const page = usePage<MergeCommitsData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.waiting} />}>
      {(data) => <Commits data={data()} />}
    </Answered>
  );
}

function Commits(props: { data: MergeCommitsData }) {
  const later = usePatience(
    () => props.data,
    ({ complete }) => !complete,
  );
  const title = () => {
    const { title, number } = props.data.merge;
    return t.commitsOf({ title, number: String(number) });
  };
  return (
    <Page title={title()} heading="own">
      <MergeHead repo={props.data.repo} merge={props.data.merge} />
      <Show
        when={props.data.commits.length > 0}
        fallback={
          <Show when={props.data.complete}>
            <p class="lead">{t.noCommits}</p>
          </Show>
        }
      >
        <CommitRows repo={props.data.repo} rows={props.data.commits} />
      </Show>
      <Show when={props.data.more}>
        <p class="muted">
          {t.lastCommits({
            known: props.data.commits.length,
            count: props.data.merge.commits,
          })}
        </p>
      </Show>
      <Show when={!props.data.complete}>
        <p class="muted" role="status">
          <Awaited later={later}>{commits.finding}</Awaited>
        </p>
      </Show>
    </Page>
  );
}
