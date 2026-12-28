import * as common from '#texts/common';
import * as t from '#texts/diff';
import { createEffect, createMemo, createSignal, Match, onSettled, Show, Switch } from 'solid-js';
import { number } from '../../app/language';
import type { Repo } from '../../api/shapes';
import type { Diff, FileChange, FileKind } from '../../api/shapes-history';
import { encodePath, repoAddress } from '../../app/addresses';
import { sizeInWords } from '../../app/size';
import { sizes } from '../../design/sizes';
import { CopyButton } from '../../design/CopyButton';
import { Icon, type IconName } from '../../design/Icon';
import { LINE } from '../../design/lines';
import { soon, watchNear } from '../../design/near';
import { Images } from './Images';
import { Lines } from './Lines';
import { Away, type Notes } from './notes';
import { isImage, writePlace, type Place } from './place';
import type { FileState } from './state';

/** `label` is for screen readers, before the path of the file. */
export const KINDS: Record<FileChange['kind'], { icon: IconName; words: string; label: string }> = {
  added: { icon: 'added', words: t.added, label: t.addedLabel },
  deleted: { icon: 'deleted', words: t.deleted, label: t.deletedLabel },
  modified: { icon: 'changed', words: t.changed, label: t.changedLabel },
  renamed: { icon: 'moved', words: t.renamed, label: t.renamedLabel },
  retyped: { icon: 'changed', words: t.retyped, label: t.retypedLabel },
};

/** How many lines came and went, always with their signs. */
export function Counts(props: { additions: number; deletions: number }) {
  return (
    <span class="counts num">
      <span class="plus">+{number(props.additions)}</span>{' '}
      <span class="minus">−{number(props.deletions)}</span>
    </span>
  );
}

interface Props {
  repo: Repo;
  diff: Diff;
  state: FileState;
  /** It is among the first, whose lines are made at once. The others follow. */
  isFirst: boolean;
  isSplit: boolean;
  ignoresSpace: boolean;
  place?: Place;
  onPick: (place: Place) => void;
  notes?: Notes;
}

/** One changed file: what happened to it, and its lines or images. */
export function File(props: Props) {
  const file = () => props.state.file();
  const isHere = () => props.place?.path === props.state.path;
  const isOpen = () => !props.state.isFolded();
  let section: HTMLElement | undefined;
  // A file far away is not laid out. This is about how high it will be, so that little moves.
  const height = () => {
    const { hunks, state, additions, deletions, binary } = file();
    if (!isOpen()) return 52;
    if (state === 'large') return 130;
    const shown = file().new ?? file().old;
    if ((binary || shown?.lfs) && isImage(shown)) return 400;
    const lines = hunks.reduce((sum, hunk) => sum + hunk.lines.length + 2, 0);
    return 52 + LINE * Math.max(2, lines || Math.min(additions + deletions, 1000));
  };
  const [asked, setAsked] = createSignal(false);
  const isMade = () => props.isFirst || asked();
  onSettled(() => {
    if (!section || isMade()) return;
    const leave = watchNear(section, (near) => near && setAsked(true));
    const forgo = soon(() => setAsked(true));
    return () => {
      leave();
      forgo();
    };
  });
  createEffect(height, (height) => section?.style.setProperty('--height', `${height}px`));

  return (
    <div
      class="sheet diff-file"
      data-path={props.state.path}
      ref={(element) => (section = element)}
    >
      <Head {...props} />
      <Show when={isOpen()}>
        <Show when={props.state.wrong()}>
          <p class="diff-words" role="alert">
            {props.state.wrong()}
          </p>
        </Show>
        <Show when={isMade()}>
          <Body {...props} place={isHere() ? props.place : undefined} />
        </Show>
      </Show>
    </div>
  );
}

function Head(props: Props) {
  const file = () => props.state.file();
  const link = () => writePlace({ path: props.state.path });
  const view = () => {
    const { repo, diff } = props;
    const side = file().new ?? file().old;
    const commit = file().new ? diff.head : diff.base;
    if (!side || !commit || side.kind === 'submodule') return undefined;
    return `${repoAddress(repo)}/src/commit/${commit}/${side.link ?? encodePath(side.path)}`;
  };
  const mode = () => {
    const { old, new: now } = file();
    return old && now && old.kind !== now.kind ? MODES[`${old.kind} ${now.kind}`] : undefined;
  };
  const path = () => (
    <a href={link()}>
      <bdi>{props.state.path}</bdi>
    </a>
  );
  return (
    <header class="diff-head">
      <button
        class="icon-button fold"
        type="button"
        aria-expanded={props.state.isFolded() ? 'false' : 'true'}
        aria-label={t.show({ path: props.state.path })}
        onClick={() => props.state.fold(!props.state.isFolded())}
      >
        <Icon name="down" />
      </button>
      <span class={['kind', file().kind]} title={KINDS[file().kind].words}>
        <Icon name={KINDS[file().kind].icon} />
        <span class="sr">{KINDS[file().kind].label} </span>
      </span>
      <h3>
        <Show when={file().kind === 'renamed' && file().old} fallback={path()}>
          {(old) =>
            t.fromTo({
              old: () => <bdi class="old-path">{old().path}</bdi>,
              to: (words) => (
                <>
                  <Icon name="arrow" />
                  <span class="sr">{words}</span>
                </>
              ),
              new: path,
            })
          }
        </Show>
      </h3>
      <Show when={file().kind === 'renamed'}>
        <span class="muted small">{t.similarity({ percent: file().similarity ?? 0 })}</span>
      </Show>
      <Show when={mode()}>
        <span class="muted small">{mode()}</span>
      </Show>
      <div class="diff-head-end">
        {props.notes?.tools?.(props.state.path)}
        <Show when={file().additions + file().deletions > 0}>
          <Counts additions={file().additions} deletions={file().deletions} />
        </Show>
        <CopyButton text={props.state.path} label={t.copyPath} />
        <Show when={view()}>
          {(view) => (
            <a
              class="icon-button"
              href={view()}
              title={t.view}
              aria-label={t.viewPath({ path: props.state.path })}
            >
              <Icon name="file" />
            </a>
          )}
        </Show>
      </div>
    </header>
  );
}

/** The kind of the file before and after. */
const MODES: Partial<Record<`${FileKind} ${FileKind}`, string>> = {
  'file program': t.modeProgram,
  'file link': t.modeLink,
  'file submodule': t.modeSubmodule,
  'program file': t.modeNoProgram,
  'program link': t.modeProgramLink,
  'program submodule': t.modeProgramSubmodule,
  'link file': t.modeLinkFile,
  'link program': t.modeLinkProgram,
  'link submodule': t.modeLinkSubmodule,
  'submodule file': t.modeSubmoduleFile,
  'submodule program': t.modeSubmoduleProgram,
  'submodule link': t.modeSubmoduleLink,
};

function Body(props: Props) {
  const file = createMemo(() => props.state.file());
  const [showsPointer, setPointer] = createSignal(false);
  const isLfs = () => Boolean(file().old?.lfs || file().new?.lfs);
  const hasImage = () => (file().binary || isLfs()) && (isImage(file().old) || isImage(file().new));
  const hasLines = () => file().hunks.length > 0;
  const lines = () => (
    <Lines
      state={props.state}
      isSplit={props.isSplit && Boolean(file().old && file().new)}
      label={props.state.path}
      marked={props.place}
      onPick={(lines) => props.onPick({ path: props.state.path, ...lines })}
      notes={props.notes}
    />
  );
  /** The lines of a large file are those of its pointer, which hardly anybody wants to see. */
  const pointerButton = () => (
    <Show when={hasLines()}>
      <button
        class="button quiet"
        type="button"
        aria-expanded={showsPointer() ? 'true' : 'false'}
        onClick={() => setPointer(!showsPointer())}
      >
        {showsPointer() ? t.hidePointer : t.showPointer}
      </button>
    </Show>
  );
  /** A file without lines on the screen can still have been spoken about. */
  const away = () => {
    const notes = props.notes;
    const isShown = hasLines() && !file().binary && (!isLfs() || showsPointer());
    return notes && !isShown ? notes.of(props.state.path) : [];
  };
  return (
    <>
      <Show when={away().length > 0}>
        <Away notes={props.notes!} path={props.state.path} places={away()} />
      </Show>
      <Switch>
        <Match when={file().state === 'later'}>
          <Later state={props.state} />
        </Match>
        <Match when={file().state === 'large'}>
          <div class="diff-words">
            <p>{t.large({ count: file().additions + file().deletions })}</p>
            <button
              class="button quiet"
              type="button"
              aria-busy={props.state.busy() ? 'true' : 'false'}
              onClick={() => props.state.load()}
            >
              {t.showChanges}
            </button>
          </div>
        </Match>
        <Match when={isLfs() && !hasImage()}>
          <div class="diff-words">
            <p>
              <strong>{t.lfs}</strong> {lfsInWords(file())}
            </p>
            {pointerButton()}
          </div>
          <Show when={showsPointer()}>{lines()}</Show>
        </Match>
        <Match when={hasImage()}>
          <Images repo={props.repo} diff={props.diff} file={file()} />
          <Show when={isLfs() && hasLines()}>
            <div class="diff-words">{pointerButton()}</div>
            <Show when={showsPointer()}>{lines()}</Show>
          </Show>
        </Match>
        <Match when={file().binary}>
          <p class="diff-words">{binaryInWords(file())}</p>
        </Match>
        <Match when={hasLines()}>
          {lines()}
          <Show when={file().state === 'cut'}>
            <p class="diff-words">{t.tooLong}</p>
          </Show>
        </Match>
        <Match when={file().state === 'cut'}>
          <p class="diff-words">{t.tooLarge}</p>
        </Match>
        <Match when={true}>
          <p class="diff-words">{nothingInWords(file(), props.ignoresSpace)}</p>
        </Match>
      </Switch>
    </>
  );
}

/** Asks for the lines of the file when it comes near the screen. */
function Later(props: { state: FileState }) {
  let box: HTMLElement | undefined;
  const [isNear, setNear] = createSignal(false);
  onSettled(() =>
    box
      ? watchNear(box, (near) => {
          setNear(near);
          if (near && !props.state.wrong()) void props.state.load();
        })
      : undefined,
  );
  const count = () => {
    const { additions, deletions } = props.state.file();
    return Math.min(1000, additions + deletions);
  };
  return (
    <div class="diff-later" ref={[(element) => (box = element), sizes(() => ({ lines: count() }))]}>
      <Show when={props.state.wrong()}>
        <button class="button quiet" type="button" onClick={() => props.state.load()}>
          {common.tryAgain}
        </button>
      </Show>
      <Show when={isNear() && !props.state.wrong()}>
        <span class="late muted">{common.loading}</span>
      </Show>
    </div>
  );
}

/** Nothing if no size is known, one if both are the same, and otherwise both. */
function sizesOf({ old, new: now }: FileChange) {
  const [before, after] = [old?.size, now?.size].map((size) =>
    size === undefined ? '' : sizeInWords(size),
  );
  if (before && after && before !== after) return { before, after };
  return after || before || undefined;
}

/** One or two sentences. */
function lfsInWords(file: FileChange): string {
  const sizes = sizesOf(file);
  const isBoth = file.old && file.new;
  return [
    isBoth && !file.old?.lfs && t.lfsNow,
    isBoth && file.old?.lfs && !file.new?.lfs && t.lfsBefore,
    sizes && (typeof sizes === 'string' ? t.size({ size: sizes }) : t.sizes(sizes)),
  ]
    .filter(Boolean)
    .join(' ');
}

function binaryInWords(file: FileChange): string {
  if (file.old?.id === file.new?.id) return t.binaryMoved;
  const sizes = sizesOf(file);
  if (!sizes) return t.binary;
  return typeof sizes === 'string' ? t.binarySize({ size: sizes }) : t.binarySizes(sizes);
}

function nothingInWords(file: FileChange, ignoresSpace: boolean): string {
  const { old, new: now } = file;
  if (old && now && old.id === now.id) return file.kind === 'renamed' ? t.moved : t.onlyMode;
  if (!old || !now) return t.empty;
  return ignoresSpace ? t.onlyBlanks : t.noLines;
}
