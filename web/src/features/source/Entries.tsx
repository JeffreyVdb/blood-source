import { useLocation } from '@solidjs/router';
import * as t from '#texts/source';
import { createMemo, createSignal, For, lazy, onSettled, Show, untrack } from 'solid-js';
import { pageAddress } from '../../api/page';
import type { Entry, Tree } from '../../api/shapes';
import { commitAddress, encodePath, repoAddress, shortId } from '../../app/addresses';
import { sizeInWords } from '../../app/size';
import { FileIcon } from '../../design/Icon';
import { whenNear } from '../../design/near';
import { sizes } from '../../design/sizes';
import { Time } from '../../design/Time';
import { hasManyPictures } from './is-picture';
import { LastCommitLine } from './LastCommitLine';

const Pictures = lazy(() => import('./Pictures'));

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
  const asPictures = () =>
    hasManyPictures(props.tree.entries) &&
    new URLSearchParams(location.search).get('display') === 'pictures';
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
        {(last) => <LastCommitLine vessel repo={props.tree.repo} commit={last()} />}
      </Show>
      <Show when={hasManyPictures(props.tree.entries)}>
        <nav class="tree-views" aria-label={t.showAs}>
          <div class="segments">
            <a href={location.pathname} aria-current={asPictures() ? undefined : 'true'}>
              {t.asList}
            </a>
            <a
              href={`${location.pathname}?display=pictures`}
              aria-current={asPictures() ? 'true' : undefined}
            >
              {t.asPictures}
            </a>
          </div>
        </nav>
      </Show>
      <Show when={!asPictures()} fallback={<Pictures entries={props.tree.entries} base={base()} />}>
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
      </Show>
      <Show when={props.tree.total > props.tree.entries.length}>
        <p class="tree-cut">
          {t.isCut({
            shown: props.tree.entries.length,
            count: props.tree.total,
            key: () => <kbd>T</kbd>,
          })}
        </p>
      </Show>
    </div>
  );
}

/** Pieces that wait for a quiet moment, in their order. */
const later: (() => void)[] = [];
let isWorking = false;
const quiet: (then: (deadline?: IdleDeadline) => void) => void =
  typeof requestIdleCallback === 'function'
    ? (then) => requestIdleCallback(then, { timeout: 100 })
    : (then) => setTimeout(() => then(), 0);

function whenQuiet(then: () => void) {
  later.push(then);
  if (isWorking) return;
  isWorking = true;
  const work = (deadline?: IdleDeadline) => {
    do {
      later.shift()?.();
    } while (later.length > 0 && deadline && deadline.timeRemaining() > 4);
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
  const isFirst = untrack(() => props.from === 0);
  const [ready, setReady] = createSignal(isFirst);
  const rows = createMemo(() =>
    ready()
      ? props.entries.map((entry): RowData => {
          const commit =
            entry.last === undefined ? undefined : props.tree.last_commits?.commits[entry.last];
          return {
            name: entry.name,
            kind: entry.kind,
            to: `${props.base}/${entry.link ?? encodeURIComponent(entry.name)}`,
            large: entry.large && { is: entry.large, size: entry.size ?? 0 },
            submodule: entry.kind === 'submodule' ? shortId(entry.id) : undefined,
            subject: commit?.subject,
            commit: commit && commitAddress(props.tree.repo, commit.id),
            at: commit?.committed_at,
          };
        })
      : [],
  );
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
              : t.entries({ from: props.from + 1, to: props.from + props.entries.length })
          }
        >
          <colgroup>
            <col class="tree-name" />
            <col class="tree-commit" />
            <col class="tree-time" />
          </colgroup>
          <thead class="sr">
            <tr>
              <th scope="col">{t.name}</th>
              <th class="tree-commit" scope="col">
                {t.lastCommit}
              </th>
              <th scope="col">{t.when}</th>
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
                      <span class="sr">{t.above}</span>
                    </a>
                  </td>
                  <td class="tree-commit" />
                  <td class="tree-time" />
                </tr>
              )}
            </Show>
            <For each={rows()} keyed={(row) => row.name}>
              {(row) => <Row row={row()} />}
            </For>
          </tbody>
        </table>
      </Show>
    </div>
  );
}

/**
 * What one row says, worked out once for all of a piece. If each row read the answer of the page
 * by itself, thousands of readers would wait for the next one whenever somebody goes elsewhere.
 */
interface RowData {
  name: string;
  kind: Entry['kind'];
  to: string;
  /** Only for a file in Git LFS. */
  large?: { is: 'here' | 'missing'; size: number };
  submodule?: string;
  subject?: string;
  commit?: string;
  at?: string;
}

function Row(props: { row: RowData }) {
  return (
    <tr>
      <td class={['tree-name', { 'with-size': props.row.large !== undefined }]}>
        <a href={props.row.to} title={props.row.name}>
          <FileIcon kind={props.row.kind} />
          <bdi dir="ltr">
            {props.row.name}
            <Show when={props.row.submodule}>
              {' '}
              <code class="muted">@ {props.row.submodule}</code>
            </Show>
          </bdi>
        </a>
        <Show when={props.row.large}>
          {(large) => (
            <span
              class="tree-size num"
              title={large().is === 'here' ? t.largeHere : t.largeMissingMore}
            >
              {large().is === 'here' ? sizeInWords(large().size) : t.largeMissing}
            </span>
          )}
        </Show>
      </td>
      <td class="tree-commit">
        <Show when={props.row.commit}>
          <a href={props.row.commit} title={props.row.subject}>
            {props.row.subject}
          </a>
        </Show>
      </td>
      <td class="tree-time">
        <Show when={props.row.at}>{(at) => <Time at={at()} />}</Show>
      </td>
    </tr>
  );
}
