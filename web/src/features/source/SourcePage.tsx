import { lazy, Match, Switch } from 'solid-js';
import type { DirData, FileData } from '../../api/shapes';
import { Answered } from '../../app/Answered';
import { pointName } from '../../app/addresses';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { RowsShape } from '../../design/Shape';
import { Entries } from './Entries';
import { useLater } from './later';
import { SourceTools } from './SourceTools';
import './source.css';

const FileView = lazy(() => import('../file/FileView'));

/** `/src/{branch,tag,commit}/...`: a directory or a file. Which of them, the server says. */
export default function SourcePage() {
  const page = usePage<DirData | FileData>();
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

const asDir = (data: DirData | FileData) => (data.page === 'dir' ? data : undefined);
const asFile = (data: DirData | FileData) => (data.page === 'file' ? data : undefined);

function Directory(props: { data: DirData }) {
  useLater(() => props.data);
  return (
    <Page title={`${props.data.path || 'Files'} at ${pointName(props.data.point)}`} heading="own">
      <SourceTools repo={props.data.repo} point={props.data.point} path={props.data.path} />
      <Entries tree={props.data} path={props.data.path} />
      {/* The README of a directory belongs here: `<Rendered>` with `readme` of docs/WEB.md. */}
    </Page>
  );
}
