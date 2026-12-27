import { createMemo, Loading, Match, Switch } from 'solid-js';
import type { Code as CodeData, FileData } from '../../api/shapes';
import { encodePath, pointName, repoAddress } from '../../app/addresses';
import { Page } from '../../app/Page';
import { Code } from '../../design/Code';
import { SourceTools } from '../source/SourceTools';

/** Beyond this it is not read into the page. */
const MOST_BYTES = 5_000_000;

/**
 * One file. PLACEHOLDER: it asks the API for the contents and shows them as plain text. When the
 * answer of the page has `file` as docs/WEB.md says, its `Code` goes into `<Code>` as it is.
 */
export default function FileView(props: { data: FileData }) {
  const file = createMemo(() => read(props.data));
  return (
    <Page title={`${props.data.path} at ${pointName(props.data.point)}`} heading="own">
      <SourceTools repo={props.data.repo} point={props.data.point} path={props.data.path} />
      <Loading fallback={<p class="muted late">Loading the file…</p>}>
        <Switch fallback={<p class="sheet panel">{file().words}</p>}>
          <Match when={file().code}>
            {(code) => (
              <div class="sheet code-sheet">
                <Code code={code()} label={props.data.path} />
              </div>
            )}
          </Match>
        </Switch>
      </Loading>
    </Page>
  );
}

async function read({ repo, point, path }: FileData): Promise<{ code?: CodeData; words?: string }> {
  try {
    const answer = await fetch(
      `/api/v1/repos${repoAddress(repo)}/raw/${encodePath(path)}?ref=${point.commit}`,
    );
    if (!answer.ok) return { words: `The server answered with an error (HTTP ${answer.status}).` };
    if (Number(answer.headers.get('Content-Length')) > MOST_BYTES) {
      void answer.body?.cancel();
      return { words: 'This file is too large to show here.' };
    }
    const text = await answer.text();
    if (text.includes('\0')) return { words: 'This file is not text.' };
    const lines = text.replace(/\r?\n$/, '').split(/\r?\n/);
    return { code: { lines, marks: [] } };
  } catch {
    return { words: 'The server is not responding. Load the page again in a moment.' };
  }
}
