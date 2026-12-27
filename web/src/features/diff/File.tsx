import { createEffect, createMemo, createSignal, Match, onSettled, Show, Switch } from 'solid-js';
import { number } from '../../app/language';
import type { Repo } from '../../api/shapes';
import type { Diff, FileChange } from '../../api/shapes-history';
import { encodePath, repoAddress } from '../../app/addresses';
import { sizeInWords } from '../../app/size';
import { sizes } from '../../design/sizes';
import { CopyButton } from '../../design/CopyButton';
import { Icon, type IconName } from '../../design/Icon';
import { LINE } from '../../design/lines';
import { soon, watchNear } from '../../design/near';
import { Images } from './Images';
import { Lines } from './Lines';
import { isImage, writePlace, type Place } from './place';
import type { FileState } from './state';

export const KINDS: Record<FileChange['kind'], { icon: IconName; words: string }> = {
  added: { icon: 'added', words: 'Added' },
  deleted: { icon: 'deleted', words: 'Deleted' },
  modified: { icon: 'changed', words: 'Changed' },
  renamed: { icon: 'moved', words: 'Renamed' },
  retyped: { icon: 'changed', words: 'Changed its kind' },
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
    if (binary && isImage(file().new ?? file().old)) return 400;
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
    return old && now && old.kind !== now.kind ? modeInWords(old.kind, now.kind) : '';
  };
  return (
    <header class="diff-head">
      <button
        class="icon-button fold"
        type="button"
        aria-expanded={props.state.isFolded() ? 'false' : 'true'}
        aria-label={`Show ${props.state.path}`}
        onClick={() => props.state.fold(!props.state.isFolded())}
      >
        <Icon name="down" />
      </button>
      <span class={['kind', file().kind]} title={KINDS[file().kind].words}>
        <Icon name={KINDS[file().kind].icon} />
        <span class="sr">{KINDS[file().kind].words}: </span>
      </span>
      <h3>
        <Show when={file().kind === 'renamed' && file().old}>
          {(old) => (
            <>
              <bdi class="old-path">{old().path}</bdi>
              <Icon name="arrow" />
              <span class="sr"> to </span>
            </>
          )}
        </Show>
        <a href={link()}>
          <bdi>{props.state.path}</bdi>
        </a>
      </h3>
      <Show when={file().kind === 'renamed'}>
        <span class="muted small">{file().similarity}% the same</span>
      </Show>
      <Show when={mode()}>
        <span class="muted small">{mode()}</span>
      </Show>
      <div class="diff-head-end">
        <Show when={file().additions + file().deletions > 0}>
          <Counts additions={file().additions} deletions={file().deletions} />
        </Show>
        <CopyButton text={props.state.path} label="Copy the path" />
        <Show when={view()}>
          {(view) => (
            <a
              class="icon-button"
              href={view()}
              title="View the file"
              aria-label={`View ${props.state.path}`}
            >
              <Icon name="file" />
            </a>
          )}
        </Show>
      </div>
    </header>
  );
}

const MODES: Record<string, string> = {
  file: 'a plain file',
  program: 'executable',
  link: 'a symbolic link',
  submodule: 'a submodule',
};
const modeInWords = (old: string, now: string) =>
  now === 'file' && old === 'program'
    ? 'No longer executable'
    : `Now ${MODES[now] ?? now}${old === 'file' ? '' : `, was ${MODES[old] ?? old}`}`;

function Body(props: Props) {
  const file = createMemo(() => props.state.file());
  const [showsPointer, setPointer] = createSignal(false);
  const isLfs = () => Boolean(file().old?.lfs || file().new?.lfs);
  const hasImage = () => file().binary && (isImage(file().old) || isImage(file().new));
  const hasLines = () => file().hunks.length > 0;
  const changed = () => number(file().additions + file().deletions);
  const lines = () => (
    <Lines
      state={props.state}
      isSplit={props.isSplit && Boolean(file().old && file().new)}
      label={props.state.path}
      marked={props.place}
      onPick={(lines) => props.onPick({ path: props.state.path, ...lines })}
    />
  );
  return (
    <Switch>
      <Match when={file().state === 'later'}>
        <Later state={props.state} />
      </Match>
      <Match when={file().state === 'large'}>
        <div class="diff-words">
          <p>{changed()} lines changed, so this file is not shown at once.</p>
          <button
            class="button quiet"
            type="button"
            aria-busy={props.state.busy() ? 'true' : 'false'}
            onClick={() => props.state.load()}
          >
            Show the changes
          </button>
        </div>
      </Match>
      <Match when={isLfs() && !hasImage()}>
        <div class="diff-words">
          <p>
            <strong>Stored with Git LFS.</strong> {lfsInWords(file())}
          </p>
          <Show when={hasLines()}>
            <button
              class="button quiet"
              type="button"
              aria-expanded={showsPointer() ? 'true' : 'false'}
              onClick={() => setPointer(!showsPointer())}
            >
              {showsPointer() ? 'Hide the pointer' : 'Show the pointer'}
            </button>
          </Show>
        </div>
        <Show when={showsPointer()}>{lines()}</Show>
      </Match>
      <Match when={hasImage()}>
        <Images repo={props.repo} diff={props.diff} file={file()} />
      </Match>
      <Match when={file().binary}>
        <p class="diff-words">{binaryInWords(file())}</p>
      </Match>
      <Match when={hasLines()}>
        {lines()}
        <Show when={file().state === 'cut'}>
          <p class="diff-words">
            This file is too long to be shown whole. These are its first changes.
          </p>
        </Show>
      </Match>
      <Match when={file().state === 'cut'}>
        <p class="diff-words">The changes of this file are too large to be shown.</p>
      </Match>
      <Match when={true}>
        <p class="diff-words">{nothingInWords(file(), props.ignoresSpace)}</p>
      </Match>
    </Switch>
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
          Try again
        </button>
      </Show>
      <Show when={isNear() && !props.state.wrong()}>
        <span class="late muted">Loading</span>
      </Show>
    </div>
  );
}

function sizesInWords({ old, new: now }: FileChange): string {
  const [before, after] = [old?.size, now?.size].map(
    (size) => size !== undefined && sizeInWords(size),
  );
  if (before && after) return before === after ? after : `${before} before, ${after} after`;
  return after || before || '';
}

function lfsInWords(file: FileChange): string {
  const sizes = sizesInWords(file);
  if (file.old && file.new && !file.old.lfs) return `It was in Git itself before. ${sizes}.`;
  if (file.old && file.new && !file.new.lfs) return `It is in Git itself now. ${sizes}.`;
  return sizes && `${sizes}.`;
}

function binaryInWords(file: FileChange): string {
  if (file.old?.id === file.new?.id) return 'A binary file, moved as it was.';
  const sizes = sizesInWords(file);
  return `A binary file${sizes && `: ${sizes}`}.`;
}

function nothingInWords(file: FileChange, ignoresSpace: boolean): string {
  const { old, new: now } = file;
  if (old && now && old.id === now.id)
    return file.kind === 'renamed' ? 'Moved as it was.' : 'Only the mode changed.';
  if (!old || !now) return 'The file is empty.';
  return ignoresSpace ? 'Only blanks changed.' : 'No lines changed.';
}
