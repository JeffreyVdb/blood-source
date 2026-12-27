import { useLocation } from '@solidjs/router';
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import { pageAddress } from '../../api/page';
import type { Entry, Tree } from '../../api/shapes';
import { commitAddress, encodePath, repoAddress, shortId } from '../../app/addresses';
import { FileIcon } from '../../design/Icon';
import { whenNear } from '../../design/near';
import { sizes } from '../../design/sizes';
import { Time } from '../../design/Time';
import { LastCommitLine } from '../file/FileHead';

/** Rows that are made and laid out together. */
const PIECE = 100;
/** So many entries are one table, all there at once. */
const FEW = 200;

/**
 * The files and directories of a directory, each with the commit that changed it last. A long
 * list is made in pieces: what is near the screen at once, the rest while the browser has nothing
 * else to do. Then all of it is there, for searching in the page. What is far away is not laid out.
 */
export function Entries(props: { tree: Tree; path: string }) {
  const location = useLocation();
  // Below the address of this page and not made from the path: a name can be other than UTF-8.
  const base = () => {
    const { repo, point } = props.tree;
    return props.path
      ? pageAddress(location.pathname)
      : `${repoAddress(repo)}/src/${point.kind}/${encodePath(point.name)}`;
  };
  const above = () => (props.path ? base().slice(0, base().lastIndexOf('/')) : undefined);
  const pieces = createMemo(() => {
    const all = props.tree.entries;
    if (all.length <= FEW) return [{ from: 0, entries: all }];
    const list: { from: number; entries: Entry[] }[] = [];
    for (let from = 0; from < all.length; from += PIECE)
      list.push({ from, entries: all.slice(from, from + PIECE) });
    return list;
  });

  return (
    <div class="sheet tree">
      <Show when={props.tree.last}>
        {(last) => <LastCommitLine repo={props.tree.repo} commit={last()} />}
      </Show>
      <For each={pieces()} keyed={(piece) => piece.from}>
        {(piece) => (
          <Piece
            tree={props.tree}
            entries={piece().entries}
            from={piece().from}
            base={base()}
            above={piece().from === 0 ? above() : undefined}
            only={pieces().length === 1}
          />
        )}
      </For>
      <Show when={props.tree.total > props.tree.entries.length}>
        <p class="tree-cut">
          These are the first {props.tree.entries.length.toLocaleString('en-GB')} of{' '}
          {props.tree.total.toLocaleString('en-GB')} entries. Press <kbd>T</kbd> to find any other
          by its name.
        </p>
      </Show>
    </div>
  );
}

/** Pieces that wait for a quiet moment, in their order. */
const later: (() => void)[] = [];
let isWorking = false;
const quiet: (then: () => void) => void =
  typeof requestIdleCallback === 'function'
    ? (then) => requestIdleCallback(then, { timeout: 500 })
    : (then) => setTimeout(then, 16);

function whenQuiet(then: () => void) {
  later.push(then);
  if (isWorking) return;
  isWorking = true;
  const work = () => {
    later.shift()?.();
    if (later.length > 0) quiet(work);
    else isWorking = false;
  };
  quiet(work);
}

function Piece(props: {
  tree: Tree;
  entries: Entry[];
  from: number;
  base: string;
  above?: string;
  only: boolean;
}) {
  // eslint-disable-next-line solid/reactivity -- a piece never becomes another one
  const isFirst = props.from === 0;
  const [ready, setReady] = createSignal(isFirst);
  let box: HTMLElement | undefined;
  onSettled(() => {
    if (ready() || !box) return;
    let gone = false;
    const make = () => !gone && setReady(true);
    whenQuiet(make);
    const stop = whenNear(box, make);
    return () => {
      gone = true;
      stop();
    };
  });
  return (
    <div
      class={['tree-piece', { far: !props.only }]}
      ref={[
        (element: HTMLElement) => (box = element),
        sizes(() => ({ rows: props.entries.length + (props.above ? 1 : 0) })),
      ]}
    >
      <Show when={ready()}>
        <table
          aria-label={
            props.only
              ? undefined
              : `Entries ${props.from + 1} to ${props.from + props.entries.length}`
          }
        >
          <colgroup>
            <col class="tree-name" />
            <col class="tree-commit" />
            <col class="tree-time" />
          </colgroup>
          <thead class="sr">
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Last commit</th>
              <th scope="col">When</th>
            </tr>
          </thead>
          <tbody>
            <Show when={props.above}>
              {(above) => (
                <tr>
                  <td class="tree-name">
                    <a href={above()}>
                      <span class="file-icon dir" aria-hidden="true">
                        ..
                      </span>
                      <span class="sr">The directory above</span>
                    </a>
                  </td>
                  <td class="tree-commit" />
                  <td class="tree-time" />
                </tr>
              )}
            </Show>
            <For each={props.entries}>
              {(entry) => <Row entry={entry} tree={props.tree} base={props.base} />}
            </For>
          </tbody>
        </table>
      </Show>
    </div>
  );
}

function Row(props: { entry: Entry; tree: Tree; base: string }) {
  const commit = () =>
    props.entry.last === undefined ? undefined : props.tree.last_commits?.commits[props.entry.last];
  return (
    <tr>
      <td class="tree-name">
        <FileIcon kind={props.entry.kind} />
        <a href={`${props.base}/${props.entry.link ?? encodeURIComponent(props.entry.name)}`}>
          {props.entry.name}
          <Show when={props.entry.kind === 'submodule'}>
            {' '}
            <code class="muted">@ {shortId(props.entry.id)}</code>
          </Show>
        </a>
      </td>
      <td class="tree-commit">
        <Show when={commit()}>
          {(commit) => <a href={commitAddress(props.tree.repo, commit().id)}>{commit().subject}</a>}
        </Show>
      </td>
      <td class="tree-time">
        <Show when={commit()}>{(commit) => <Time at={commit().committed_at} />}</Show>
      </td>
    </tr>
  );
}
