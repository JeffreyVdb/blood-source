import { createEffect, createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import type { Repo } from '../../api/shapes';
import { useActions } from '../../app/actions';
import { isPhone } from '../../design/media';
import { soon, watchNear } from '../../design/near';
import { CommitRow } from './CommitRow';
import { columnWidth, drawGraph, type Look } from './draw';
import { MOST_LANES } from './lanes';
import type { Loaded } from './loaded';

/** Rows are made and drawn in blocks of so many. */
const BLOCK = 50;
/** The heights of a row, as in history.css. */
const ROW = 44;
const PHONE_ROW = 68;

const DESKTOP: Look = { row: ROW, lane: 23, left: 18, lanes: MOST_LANES };
/** On a phone only the default branch is drawn apart. The others are one vessel and a number. */
const PHONE: Look = { row: PHONE_ROW, lane: 22, left: 14, lanes: 1 };

/**
 * A list of commits of any length, with the graph at its left if there is one. Rows far from the
 * screen are made when the browser has time, so that searching in the page finds them, and are
 * not laid out. The graph is drawn near the screen only, and again when more of it is known.
 */
export function CommitList(props: { repo: Repo; list: Loaded; path?: string }) {
  let box: HTMLElement | undefined;
  const blocks = createMemo(() =>
    Array.from({ length: Math.ceil(props.list.count() / BLOCK) }, (_, at) => at),
  );
  // The column keeps its width while more commits come in. What does not fit in is folded.
  const look = createMemo<Look | undefined>((before) => {
    const { lanes } = props.list;
    if (!lanes) return undefined;
    if (isPhone()) return PHONE;
    if (before && before !== PHONE) return before;
    return { ...DESKTOP, lanes: props.list.more ? Math.max(3, lanes.width) : lanes.width || 1 };
  });
  const width = () => {
    const now = look();
    const lanes = props.list.lanes;
    if (!now || !lanes) return 0;
    return columnWidth(
      now,
      props.list.more || lanes.width > now.lanes ? now.lanes + 1 : lanes.width,
    );
  };
  createEffect(width, (width) => box?.style.setProperty('--graph', `${width}px`));

  const step = (by: 1 | -1) => {
    const links = [...(box?.querySelectorAll<HTMLElement>('.commit-subject') ?? [])];
    const at = links.indexOf(
      document.activeElement
        ?.closest('.commit-row')
        ?.querySelector('.commit-subject') as HTMLElement,
    );
    // From nowhere it begins at the first row on the screen.
    const next =
      at < 0 ? links.find((link) => link.getBoundingClientRect().top > 0) : links[at + by];
    next?.focus();
  };
  useActions(() => [
    { words: 'Next commit', group: 'This list', keys: 'j', unlisted: true, run: () => step(1) },
    {
      words: 'Previous commit',
      group: 'This list',
      keys: 'k',
      unlisted: true,
      run: () => step(-1),
    },
  ]);

  return (
    <div
      class={['sheet', 'commit-list', { 'with-graph': look() !== undefined }]}
      role="list"
      aria-label="Commits"
      ref={(element) => (box = element)}
    >
      <For each={blocks()}>
        {(at) => (
          <Block repo={props.repo} list={props.list} path={props.path} at={at} look={look()} />
        )}
      </For>
    </div>
  );
}

function Block(props: { repo: Repo; list: Loaded; path?: string; at: number; look?: Look }) {
  let block: HTMLElement | undefined;
  let svg: SVGSVGElement | undefined;
  const first = () => props.at * BLOCK;
  const size = createMemo(() => Math.min(BLOCK, props.list.count() - first()));
  // The first screens are there at once.
  const [asked, setAsked] = createSignal(false);
  const made = () => asked() || props.at < 2;
  const [near, setNear] = createSignal(false);
  onSettled(() => {
    if (!block) return;
    const leave = watchNear(block, (near) => {
      setNear(near);
      if (near) setAsked(true);
    });
    const forgo = soon(() => setAsked(true));
    return () => {
      leave();
      forgo();
    };
  });
  createEffect(size, (size) => block?.style.setProperty('--rows', String(size)));
  createEffect(
    () => ({
      list: props.list,
      look: near() ? props.look : undefined,
      first: first(),
      size: size(),
      // With more commits below, vessels grow wider and lead on.
      count: props.list.count(),
    }),
    ({ list, look, first, size }) => {
      if (!look || !svg || !list.lanes) return;
      drawGraph(svg, list.lanes, first, size, look, (row) =>
        Boolean(list.rows[row]?.refs?.some((ref) => ref.kind === 'tag')),
      );
    },
  );
  const rows = createMemo(() => (made() ? props.list.rows.slice(first(), first() + size()) : []));
  return (
    <div class="commit-block" ref={(element) => (block = element)}>
      <Show when={props.look}>
        {/* What it shows is in the rows too: names, and that a commit is a merge. */}
        <svg class="graph" aria-hidden="true" ref={(element) => (svg = element)} />
      </Show>
      <For each={rows()}>
        {(row) => <CommitRow repo={props.repo} row={row} path={props.path} />}
      </For>
    </div>
  );
}
