import { createMemo, For, Match, Show, Switch } from 'solid-js';
import type { CommitLine, Repo } from '../../api/shapes';
import type { BlameAnswer, BlameRange } from '../../api/shapes-source';
import { useActions } from '../../app/actions';
import { Answered } from '../../app/Answered';
import { commitAddress, placeAddress, pointName, repoAddress } from '../../app/addresses';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Code } from '../../design/Code';
import { Icon } from '../../design/Icon';
import type { Block } from '../../design/lines';
import { CodeShape } from '../../design/Shape';
import { sizes } from '../../design/sizes';
import { Time } from '../../design/Time';
import { FileHead } from '../file/FileHead';
import { AGES, ageOf } from '../file/words';
import { useBlameLater } from '../source/later';
import { SourceTools } from '../source/SourceTools';
import { piecesOf } from './pieces';
import '../file/file.css';
import './blame.css';

/** `/{owner}/{repo}/blame/{branch,tag,commit}/...`: each line with the commit that made it. */
export default function BlamePage() {
  const page = usePage<BlameAnswer>();
  return (
    <Answered page={page()} waiting={<CodeShape title="Blame" />}>
      {(data) => (
        <Page title={`Blame of ${data().path} at ${pointName(data().point)}`} heading="own">
          <Blame data={data()} />
        </Page>
      )}
    </Answered>
  );
}

function Blame(props: { data: BlameAnswer }) {
  useBlameLater(() => props.data);
  const address = () => placeAddress(props.data.repo, props.data.point, props.data);
  useActions(() => [
    { words: 'Back to the file', group: 'This file', icon: 'file', keys: 'b', to: address() },
  ]);
  const code = () => props.data.file.code;
  const pieces = createMemo(() => piecesOf(props.data.blame?.ranges ?? []));
  const now = Date.now();
  return (
    <>
      <SourceTools {...props.data} view="blame" />
      <div class="sheet code-sheet file-sheet blame-page">
        <FileHead at={props.data} view="blame" />
        <Show
          when={code()}
          fallback={
            <p class="file-other">
              <span>
                Only text has lines that somebody wrote. <a href={address()}>Open the file</a>
              </span>
            </p>
          }
        >
          {(code) => (
            <>
              <div class="blame-head" role="status">
                <Switch>
                  <Match when={props.data.blame === null}>
                    <p>
                      <span class="blame-busy">
                        <Icon name="wait" />
                      </span>
                      Looking through the history for who changed what. You can read on meanwhile.
                    </p>
                  </Match>
                  <Match when={props.data.blame?.complete === false}>
                    <p>
                      The history of this file is too long to go through all of it. Lines without a
                      commit are older than what was read.
                    </p>
                  </Match>
                </Switch>
                <Ages />
              </div>
              <Code
                code={code()}
                label={props.data.path}
                beside={(block: Block) => (
                  <For each={pieces().get(block.first) ?? []}>
                    {({ range, first, lines }) => (
                      <Piece
                        repo={props.data.repo}
                        range={range}
                        commit={props.data.blame?.commits[range.commit]}
                        first={first - block.first}
                        lines={lines}
                        isStart={first === range.first}
                        now={now}
                      />
                    )}
                  </For>
                )}
              />
            </>
          )}
        </Show>
      </div>
    </>
  );
}

/** What the strips mean. */
function Ages() {
  return (
    <ul class="ages" aria-label="Age of the lines">
      <For each={AGES}>
        {(words, step) => (
          <li>
            <span class={['age', `age-${step()}`]} />
            {words}
          </li>
        )}
      </For>
    </ul>
  );
}

/** The lines of one commit that stand together, or the part of them in this block. */
function Piece(props: {
  repo: Repo;
  range: BlameRange;
  commit?: CommitLine;
  first: number;
  lines: number;
  isStart: boolean;
  now: number;
}) {
  return (
    <div
      class={['piece', { start: props.isStart, tall: props.lines > 1 }]}
      ref={sizes(() => ({ first: props.first, lines: props.lines }))}
    >
      <Show when={props.commit} fallback={<span class="piece-words muted">Older</span>}>
        {(commit) => (
          <>
            <a
              class="piece-words"
              href={commitAddress(props.repo, commit().id)}
              title={`${commit().subject}\n${commit().author.name}`}
            >
              <span class="piece-author">{commit().author.name}</span>
              <span class="piece-subject">{commit().subject}</span>
              <span class="piece-time">
                <Time at={commit().authored_at} />
              </span>
            </a>
            <Show when={props.isStart && props.range.before}>
              {(before) => (
                <a
                  class="piece-before"
                  href={`${repoAddress(props.repo)}/blame/commit/${before().commit}/${before().link}#L${props.range.original}`}
                  aria-label={`Blame before this change, line ${props.range.first}`}
                  title="Blame before this change"
                >
                  <Icon name="history" />
                </a>
              )}
            </Show>
            <span class={['age', `age-${ageOf(commit().authored_at, props.now)}`]} />
          </>
        )}
      </Show>
    </div>
  );
}
