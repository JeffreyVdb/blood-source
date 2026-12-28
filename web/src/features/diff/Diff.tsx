import { useLocation, useNavigate, usePreloadRoute } from '@solidjs/router';
import * as common from '#texts/common';
import * as t from '#texts/diff';
import { createEffect, createMemo, createSignal, For, onCleanup, onSettled, Show } from 'solid-js';
import type { Repo } from '../../api/shapes';
import type { Diff as DiffData } from '../../api/shapes-history';
import { remember, remembered, useActions } from '../../app/actions';
import { Dialog } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { isPhone } from '../../design/media';
import { watchNear } from '../../design/near';
import { Picker, type Choice } from '../../design/Picker';
import { Counts, File, KINDS } from './File';
import type { Notes } from './notes';
import { readPlace, writePlace, type Place } from './place';
import type { FileState } from './state';
import { stateOf } from './state';
import './diff.css';

const SPLIT = 'blood-source.diff-side-by-side';
const [wantsSplit, setWantsSplit] = createSignal(remembered(SPLIT) !== null);
/** So many files are made at once. The others follow when the browser has time. */
const FIRST = 6;
/** A file that begins above this is the one that somebody looks at. It is scrolled to 88 pixels. */
const TOP = 100;

const TOUCHED = ['wheel', 'touchstart', 'keydown', 'pointerdown'] as const;
/** So many frames in one place, and it stays there. */
const STILL = 5;
const MOST_FRAMES = 60;

/**
 * Scrolls to something and keeps it there until the page is still. Files that were never near the
 * screen have a guessed height, and move what is below them once they are drawn. Whoever does
 * something in between goes first.
 */
function leadTo(to: () => Element | null | undefined, block: ScrollLogicalPosition) {
  let [frame, still, frames, last] = [0, 0, 0, NaN];
  let isOver = false;
  const end = () => {
    isOver = true;
    cancelAnimationFrame(frame);
    for (const kind of TOUCHED) window.removeEventListener(kind, end);
  };
  const look = () => {
    const target = to();
    if (!target?.isConnected) return end();
    const top = target.getBoundingClientRect().top;
    still = Math.abs(top - last) < 1 ? still + 1 : 0;
    if (still >= STILL || ++frames > MOST_FRAMES) return end();
    target.scrollIntoView({ block, behavior: 'instant' });
    last = target.getBoundingClientRect().top;
    frame = requestAnimationFrame(look);
  };
  look();
  // The key or the click that led here is still on its way.
  setTimeout(() => {
    if (isOver) return;
    for (const kind of TOUCHED) window.addEventListener(kind, end, { passive: true });
  });
  return end;
}

/**
 * What changed between two commits: the list of the files, and each with its lines. `#path` in
 * the address leads to a file, `#path:R10-R12` to lines of the new one, with `L` of the old one.
 */
export function Diff(props: {
  repo: Repo;
  diff: DiffData;
  ignoresSpace: boolean;
  /** What a review puts into it. */
  notes?: Notes;
  /**
   * These are chosen files, without counts of lines. `total` can say more, but there are no others to ask
   * for: whoever shows this says which are missing, and why.
   */
  isPart?: boolean;
}) {
  const location = useLocation();
  const navigate = useNavigate();
  const preload = usePreloadRoute();
  let box: HTMLElement | undefined;
  const state = createMemo(() => stateOf(props.repo, props.diff, props.ignoresSpace));
  const files = () => state().files();
  const isSplit = () => wantsSplit() && !isPhone();
  const [picking, setPicking] = createSignal(false);

  const split = (on: boolean) => {
    remember(SPLIT, on ? '1' : null);
    setWantsSplit(on);
  };
  const spaceAddress = () => {
    const query = new URLSearchParams(location.search);
    if (props.ignoresSpace) query.delete('w');
    else query.set('w', '1');
    const text = query.toString();
    return location.pathname + (text && `?${text}`);
  };

  const place = createMemo(() => readPlace(location.hash));
  const pick = (place: Place) =>
    navigate(location.pathname + location.search + writePlace(place), {
      replace: true,
      scroll: false,
    });

  const sectionOf = (path: string) =>
    [...(box?.querySelectorAll<HTMLElement>('.diff-file') ?? [])].find(
      (section) => section.dataset.path === path,
    );
  let letGo: (() => void) | undefined;
  onCleanup(() => letGo?.());
  const lead = (to: () => Element | null | undefined, block: ScrollLogicalPosition) => {
    letGo?.();
    letGo = leadTo(to, block);
  };
  const goTo = (path: string) => {
    const section = sectionOf(path);
    lead(() => section, 'start');
    section?.querySelector<HTMLElement>('.fold')?.focus({ preventScroll: true });
  };
  // A link to a file or a line leads there when the page opens. A click on a number does not,
  // and neither do files that are loaded after somebody was there.
  let reached: Place | undefined;
  createEffect(
    () => ({ to: place(), known: files().length, total: props.diff.total }),
    ({ to, known, total }) => {
      if (!to || to === reached) return;
      const frame = requestAnimationFrame(() => {
        const section = sectionOf(to.path);
        if (!section) {
          if (known < total && !props.isPart) void state().more();
          return;
        }
        reached = to;
        const lit = () => section.querySelector('.marked-lines');
        const at = (lit() ?? section).getBoundingClientRect();
        if (at.top >= 0 && at.top < window.innerHeight - 60) return;
        lead(() => lit() ?? section, lit() ? 'center' : 'start');
      });
      return () => cancelAnimationFrame(frame);
    },
  );

  /** The file at the upper edge of the window, by its place in the list. */
  const current = () => {
    const sections = [...(box?.querySelectorAll<HTMLElement>('.diff-file') ?? [])];
    const at = sections.findIndex((section) => section.getBoundingClientRect().bottom > TOP);
    const top = sections[at]?.getBoundingClientRect().top ?? 0;
    return { at: at < 0 ? sections.length : at, isAbove: top < -4, isBelow: top > TOP };
  };
  const step = (by: 1 | -1) => {
    const { at, isAbove, isBelow } = current();
    // Backwards it goes to the beginning of a file first, and forwards to the one coming up.
    const to = by === 1 ? (isBelow ? at : at + 1) : isAbove ? at : at - 1;
    const file = files()[to];
    if (file) goTo(file.path);
  };
  const foldAll = () => {
    const isOpen = files().some((file) => !file.isFolded());
    for (const file of files()) file.fold(isOpen);
  };

  useActions(() => {
    const group = t.changedFiles;
    if (files().length === 0) return [];
    return [
      { words: t.next, group, keys: 'j', unlisted: true, run: () => step(1) },
      { words: t.previous, group, keys: 'k', unlisted: true, run: () => step(-1) },
      {
        words: t.goTo,
        group,
        icon: 'file',
        keys: 'f',
        run: () => setPicking(true),
      },
      {
        words: isSplit() ? t.showOneColumn : t.showSideBySide,
        group,
        keys: 'u',
        run: () => split(!wantsSplit()),
      },
      {
        words: props.ignoresSpace ? t.showBlankChanges : t.ignoreBlankChanges,
        group,
        keys: 'b',
        run: () => navigate(spaceAddress(), { scroll: false }),
      },
      { words: t.foldAll, group, run: foldAll },
    ];
  });

  return (
    <section
      class={['diff-view', { split: isSplit() }]}
      aria-label={t.changes}
      ref={(element) => (box = element)}
    >
      <div class="diff-tools">
        <h2>{t.count({ count: props.diff.total })}</h2>
        <Show when={!props.isPart}>
          <Counts additions={props.diff.additions} deletions={props.diff.deletions} />
        </Show>
        <div class="diff-tools-end">
          <button
            class="button quiet"
            type="button"
            aria-pressed={props.ignoresSpace ? 'true' : 'false'}
            onClick={() => navigate(spaceAddress(), { scroll: false })}
            onPointerEnter={() => preload(spaceAddress(), { preloadData: true })}
          >
            <Show when={props.ignoresSpace}>
              <Icon name="check" />
            </Show>
            {t.ignoreBlanks}
          </button>
          <div class="segments split-choice" role="group" aria-label={t.layout}>
            <button
              type="button"
              aria-pressed={wantsSplit() ? 'false' : 'true'}
              onClick={() => split(false)}
            >
              {t.oneColumn}
            </button>
            <button
              type="button"
              aria-pressed={wantsSplit() ? 'true' : 'false'}
              onClick={() => split(true)}
            >
              {t.sideBySide}
            </button>
          </div>
        </div>
      </div>
      <Show when={props.diff.left_out}>
        {(count) => <p class="muted">{t.leftOut({ count: count() })}</p>}
      </Show>
      <Show when={files().length > 1}>
        <FileList files={files()} total={props.diff.total} onGo={goTo} />
      </Show>
      <For each={files()}>
        {(file, at) => (
          <File
            repo={props.repo}
            diff={props.diff}
            state={file}
            isFirst={at() < FIRST}
            isSplit={isSplit()}
            ignoresSpace={props.ignoresSpace}
            place={place()}
            onPick={pick}
            notes={props.notes}
          />
        )}
      </For>
      <Show when={!props.isPart && files().length < props.diff.total}>
        <MoreFiles
          left={props.diff.total - files().length}
          busy={state().busy()}
          wrong={state().wrong()}
          onMore={() => state().more()}
        />
      </Show>
      <Show when={picking()}>
        <PickFile
          files={files()}
          onClose={() => setPicking(false)}
          onPick={(path) => {
            setPicking(false);
            // After the dialog has given the focus back.
            requestAnimationFrame(() => goTo(path));
          }}
        />
      </Show>
    </section>
  );
}

const KEPT_OPEN = 'blood-source.diff-files-shut';

/** All changed files, each a link to its place. A long list scrolls in itself. */
function FileList(props: { files: FileState[]; total: number; onGo: (path: string) => void }) {
  const [isOpen, setOpen] = createSignal(remembered(KEPT_OPEN) === null);
  const toggle = () => {
    remember(KEPT_OPEN, isOpen() ? '1' : null);
    setOpen(!isOpen());
  };
  return (
    <div class="sheet diff-files">
      <button
        class="diff-files-head"
        type="button"
        aria-expanded={isOpen() ? 'true' : 'false'}
        onClick={toggle}
      >
        <Icon name="down" />
        {isOpen() ? t.changedFiles : t.showFiles}
      </button>
      <Show when={isOpen()}>
        <ul class="diff-names">
          <For each={props.files}>
            {(file) => (
              <li>
                <a
                  href={writePlace({ path: file.path })}
                  onClick={(event) => {
                    if (event.ctrlKey || event.metaKey || event.shiftKey) return;
                    // The address changes too, which leads there a second time and does no harm.
                    props.onGo(file.path);
                  }}
                >
                  <Name file={file} />
                </a>
              </li>
            )}
          </For>
        </ul>
        <Show when={props.files.length < props.total}>
          <p class="diff-words muted">
            {t.first({ known: props.files.length, count: props.total })}
          </p>
        </Show>
      </Show>
    </div>
  );
}

function Name(props: { file: FileState }) {
  const change = () => props.file.file();
  return (
    <>
      <span class={['kind', change().kind]}>
        <Icon name={KINDS[change().kind].icon} />
        <span class="sr">{KINDS[change().kind].label} </span>
      </span>
      <bdi class="diff-name">{props.file.path}</bdi>
      <Show when={change().additions + change().deletions > 0}>
        <Counts additions={change().additions} deletions={change().deletions} />
      </Show>
    </>
  );
}

const SHOWN = 100;

function PickFile(props: {
  files: FileState[];
  onPick: (path: string) => void;
  onClose: () => void;
}) {
  const [text, setText] = createSignal('');
  const choices = createMemo<Choice[]>(() => {
    const words = text().toLowerCase().split(/\s+/).filter(Boolean);
    const fits = props.files.filter((file) => {
      const path = file.path.toLowerCase();
      return words.every((word) => path.includes(word));
    });
    return fits.slice(0, SHOWN).map((file) => ({ id: file.path, content: <Name file={file} /> }));
  });
  return (
    <Dialog title={t.goTo} kind="top" onClose={() => props.onClose()}>
      <Picker
        label={t.goTo}
        placeholder={t.pathPart}
        text={text()}
        onText={setText}
        groups={[{ name: '', choices: choices() }]}
        none={<p>{t.noSuchFile}</p>}
        onPick={(choice) => props.onPick(choice.id)}
      />
    </Dialog>
  );
}

/** The files after the first thousand. They come when somebody gets there. */
function MoreFiles(props: { left: number; busy: boolean; wrong: string; onMore: () => void }) {
  let box: HTMLElement | undefined;
  onSettled(() =>
    box ? watchNear(box, (near) => near && !props.wrong && props.onMore()) : undefined,
  );
  return (
    <div class="list-end" ref={(element) => (box = element)}>
      <Show when={props.wrong}>
        <p role="alert">{props.wrong}</p>
      </Show>
      <button
        class="button quiet"
        type="button"
        aria-busy={props.busy ? 'true' : 'false'}
        onClick={() => props.onMore()}
      >
        {props.wrong ? common.tryAgain : t.moreFiles({ count: props.left })}
      </button>
    </div>
  );
}
