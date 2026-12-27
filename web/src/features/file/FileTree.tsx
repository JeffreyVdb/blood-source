import { useNavigate } from '@solidjs/router';
import * as t from '#texts/file';
import * as repository from '#texts/repository';
import { createEffect, createMemo, createSignal, createUniqueId, For, Show } from 'solid-js';
import { inWords } from '../../api/client';
import { fetchPage } from '../../api/page';
import type { Point, Repo } from '../../api/shapes';
import { pointAddress } from '../../app/addresses';
import { Icon } from '../../design/Icon';
import { sizes } from '../../design/sizes';
import { filesOf } from '../repository/GoToFile';
import { above, moveTo, PathTree, typedTo, type Row } from './tree';

/** Heights of a line, as in ui/blood.css: with a mouse, and for a finger. */
const ROW = 30;
const TALL_ROW = 44;
/** Lines that are there above and below what one sees. */
const MORE = 12;
/** The server sends no more: docs/WEB.md. */
const MOST_FILES = 100_000;
const TYPING_MS = 600;
/** Somebody who holds an arrow key down passes many files. */
const STAY_MS = 90;

/** Which directories are open in each repository, for as long as the tab is. */
const opened = new Map<number, ReadonlySet<string>>();
const trees = new WeakMap<readonly string[], PathTree>();

function treeOf(paths: readonly string[]): PathTree {
  const tree = trees.get(paths) ?? new PathTree(paths);
  trees.set(paths, tree);
  return tree;
}

/**
 * All files of a commit as a tree. Only the lines near what one sees are in the document, so a
 * tree of 100,000 files is as fast as a small one. The focus stays on the tree itself, which says
 * which line is meant: arrows, Home, End, Enter, and the first letters of a name.
 */
export function FileTree(props: {
  repo: Repo;
  point: Point;
  path: string;
  /** For a finger: higher lines. */
  tall?: boolean;
  /** Called when somebody has chosen a file. */
  onPick?: () => void;
}) {
  const navigate = useNavigate();
  const id = createUniqueId();
  let box: HTMLElement | undefined;
  const height = () => (props.tall ? TALL_ROW : ROW);

  const [tree, setTree] = createSignal<PathTree>();
  const [isCut, setCut] = createSignal(false);
  const [error, setError] = createSignal('');
  const [open, setOpenNow] = createSignal<ReadonlySet<string>>(new Set<string>());
  const [active, setActive] = createSignal('');
  const [seen, setSeen] = createSignal({ top: 0, height: 900 });

  const setOpen = (next: ReadonlySet<string>) => {
    opened.set(props.repo.id, next);
    setOpenNow(() => next);
  };

  createEffect(
    () => ({ repo: props.repo, commit: props.point.commit }),
    ({ repo, commit }) => {
      let left = false;
      filesOf(repo, commit).then(
        (files) => {
          if (left) return;
          setTree(() => treeOf(files.paths));
          setCut(!files.complete);
          setError('');
        },
        (error) => !left && setError(inWords(error)),
      );
      return () => void (left = true);
    },
  );
  // The tree follows the file: the directories above it open, and it is in view.
  createEffect(
    () => ({ id: props.repo.id, path: props.path }),
    ({ id, path }) => {
      setOpen(new Set([...(opened.get(id) ?? []), ...above(path)]));
      setActive(path);
    },
  );

  const rows = createMemo(() => tree()?.rows(open()) ?? []);
  const activeRow = createMemo(() => rows().find((row) => row.path === active()));
  const shown = createMemo(() => {
    const from = Math.max(0, Math.floor(seen().top / height()) - MORE);
    const to = Math.ceil((seen().top + seen().height) / height()) + MORE;
    const near = rows().slice(from, to);
    // The active one is always there: `aria-activedescendant` names it.
    const now = activeRow();
    if (!now || (now.at >= from && now.at < to)) return near;
    return now.at < from ? [now, ...near] : [...near, now];
  });

  const look = () => {
    if (box) setSeen({ top: box.scrollTop, height: box.clientHeight || 900 });
  };
  const bringIntoView = (at: number, middle: boolean) => {
    if (!box) return;
    const top = at * height();
    const { scrollTop, clientHeight } = box;
    if (top >= scrollTop && top + height() <= scrollTop + clientHeight) return;
    if (middle) box.scrollTop = top - clientHeight / 2;
    else box.scrollTop = top < scrollTop ? top : top + height() - clientHeight;
    look();
  };
  createEffect(
    () => activeRow()?.at,
    (at, before) => {
      if (at !== undefined) bringIntoView(at, before === undefined);
    },
  );
  createEffect(
    () => rows().length > 0,
    () => look(),
  );

  const address = (row: Row) => pointAddress(props.repo, props.point, row.path);
  const toggle = (row: Row) => {
    const next = new Set(open());
    if (!next.delete(row.path)) next.add(row.path);
    setOpen(next);
  };
  const use = (row: Row) => {
    setActive(row.path);
    if (row.isDir) return toggle(row);
    navigate(address(row));
    props.onPick?.();
  };

  // Whoever goes through the files by keyboard gets each of them without a wait, too.
  createEffect(
    () => {
      const row = activeRow();
      return row && !row.isDir && row.path !== props.path ? address(row) : undefined;
    },
    (address) => {
      if (!address) return;
      const timer = setTimeout(() => void fetchPage(address), STAY_MS);
      return () => clearTimeout(timer);
    },
  );

  let typed = '';
  let typedAt = 0;
  const press = (event: KeyboardEvent) => {
    if (event.ctrlKey || event.metaKey || event.altKey || rows().length === 0) return;
    const now = activeRow()?.at ?? -1;
    const row = rows()[now];
    let to: number | undefined;
    if (event.key === 'Enter' || (event.key === ' ' && !typed)) {
      if (row) use(row);
    } else if (event.key === 'ArrowRight' && row?.isDir && !row.open) {
      toggle(row);
    } else if (event.key === 'ArrowLeft' && row?.open) {
      toggle(row);
    } else if (event.key.length === 1) {
      typed = performance.now() - typedAt < TYPING_MS ? typed + event.key : event.key;
      typedAt = performance.now();
      to = typedTo(typed, rows(), now);
    } else {
      to = moveTo(event.key, rows(), now);
      if (to === undefined) return;
    }
    event.preventDefault();
    const next = to === undefined ? undefined : rows()[to];
    if (next) setActive(next.path);
  };

  const click = (event: MouseEvent, row: Row) => {
    // A new tab or window is the browser's, and the address is that of the link.
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    box?.focus({ preventScroll: true });
    use(row);
  };

  return (
    <Show when={!error()} fallback={<p class="files-note">{error()}</p>}>
      <div
        class={['files-tree', { tall: props.tall }]}
        role="tree"
        aria-label={repository.files}
        aria-busy={tree() ? undefined : 'true'}
        aria-activedescendant={activeRow() ? `${id}-${activeRow()?.at}` : undefined}
        tabindex="0"
        ref={(element) => (box = element)}
        onScroll={look}
        onKeyDown={press}
      >
        <div class="files-all" role="none" ref={sizes(() => ({ rows: rows().length }))}>
          <For each={shown()} keyed={(row) => row.path}>
            {(row) => (
              <a
                id={`${id}-${row().at}`}
                class={['files-row', { active: row().path === active() }]}
                role="treeitem"
                tabindex="-1"
                href={row().isDir ? undefined : address(row())}
                title={row().name}
                aria-level={row().level}
                aria-posinset={row().place}
                aria-setsize={row().among}
                aria-expanded={row().isDir ? (row().open ? 'true' : 'false') : undefined}
                aria-current={row().path === props.path ? 'page' : undefined}
                ref={sizes(() => ({ at: row().at, level: row().level }))}
                onClick={(event) => click(event, row())}
              >
                <span class={['files-turn', { open: row().open }]}>
                  {row().isDir ? <Icon name="down" /> : null}
                </span>
                <Icon name={row().isDir ? 'folder' : 'file'} />
                <span class="files-name">{row().name}</span>
              </a>
            )}
          </For>
        </div>
      </div>
      <Show when={isCut()}>
        <p class="files-note">{t.treeIsCut({ count: MOST_FILES })}</p>
      </Show>
    </Show>
  );
}
