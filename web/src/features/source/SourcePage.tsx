import * as t from '#texts/source';
import { lazy, Match, Switch } from 'solid-js';
import { usePatience } from '../../api/patient';
import type { DirAnswer, FileAnswer } from '../../api/shapes-source';
import { Answered } from '../../app/Answered';
import { pointName } from '../../app/addresses';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { RowsShape } from '../../design/Shape';
import { Entries } from './Entries';
import { Readme } from './Markdown';
import { SourceTools } from './SourceTools';
import './source.css';

const FileView = lazy(() => import('../file/FileView'));

/** `/src/{branch,tag,commit}/...`: a directory or a file. Which of them, the server says. */
export default function SourcePage() {
  const page = usePage<DirAnswer | FileAnswer>();
  return (
    <Answered page={page()} waiting={<RowsShape />}>
      {(data) => (
        <Switch>
          <Match when={asDir(data())}>{(dir) => <Directory data={dir()} />}</Match>
          <Match when={asFile(data())}>{(file) => <FileView data={file()} />}</Match>
        </Switch>
      )}
    </Answered>
  );
}

const asDir = (data: DirAnswer | FileAnswer) => (data.page === 'dir' ? data : undefined);
const asFile = (data: DirAnswer | FileAnswer) => (data.page === 'file' ? data : undefined);

function Directory(props: { data: DirAnswer }) {
  usePatience(
    () => props.data,
    ({ last, last_commits }) => !last || !last_commits,
  );
  const title = () => {
    const { path } = props.data;
    const point = pointName(props.data.point);
    return path ? t.titleOfPath({ path, point }) : t.titleOfTop({ point });
  };
  return (
    <Page title={title()} heading="own">
      <SourceTools
        repo={props.data.repo}
        point={props.data.point}
        path={props.data.path}
        link={props.data.link}
      />
      <Entries tree={props.data} path={props.data.path} />
      <Readme repo={props.data.repo} point={props.data.point} readme={props.data.readme} />
    </Page>
  );
}
