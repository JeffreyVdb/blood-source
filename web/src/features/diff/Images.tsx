import * as t from '#texts/diff';
import { createSignal, createUniqueId, Show } from 'solid-js';
import type { Repo } from '../../api/shapes';
import type { Diff, FileChange, Side } from '../../api/shapes-history';
import { encodePath, repoAddress } from '../../app/addresses';
import { sizeInWords } from '../../app/size';
import { isImage } from './place';

/** Where the bytes of a file are, as they were at a commit. Of a large file these are not in Git. */
const bytesAddress = (repo: Repo, commit: string, side: Side) =>
  `${repoAddress(repo)}/${side.lfs ? 'media' : 'raw'}/commit/${commit}/${side.link ?? encodePath(side.path)}`;

/** What an image is in the change: the words below it, and its name for screen readers. */
const ROLES = {
  before: { words: t.before, name: t.pathBefore },
  after: { words: t.after, name: t.pathAfter },
  added: { words: t.imageAdded, name: t.pathAdded },
  deleted: { words: t.imageDeleted, name: t.pathDeleted },
  unchanged: { words: t.imageUnchanged, name: t.pathUnchanged },
};

/**
 * An image before and after. Both lie in frames of a fixed height, so nothing moves when they
 * come, and they come only near the screen. Two of them can be laid over each other, with a
 * slider that says how much of which is seen.
 */
export function Images(props: { repo: Repo; diff: Diff; file: FileChange }) {
  const [isOver, setOver] = createSignal(false);
  const id = createUniqueId();
  let frame: HTMLElement | undefined;
  const before = () =>
    isImage(props.file.old) && props.diff.base && props.file.old
      ? bytesAddress(props.repo, props.diff.base, props.file.old)
      : undefined;
  const after = () =>
    isImage(props.file.new) && props.file.new
      ? bytesAddress(props.repo, props.diff.head, props.file.new)
      : undefined;
  const isSame = () => props.file.old?.id === props.file.new?.id;
  const both = () => (isSame() ? undefined : before() && after());

  return (
    <div class="images">
      <Show when={both()}>
        <div class="segments" role="group" aria-label={t.compareImages}>
          <button
            type="button"
            aria-pressed={isOver() ? 'false' : 'true'}
            onClick={() => setOver(false)}
          >
            {t.sideBySide}
          </button>
          <button
            type="button"
            aria-pressed={isOver() ? 'true' : 'false'}
            onClick={() => setOver(true)}
          >
            {t.onTop}
          </button>
        </div>
      </Show>
      <Show
        when={isOver() && both()}
        fallback={
          <div class="image-pair">
            <Show when={!isSame() && props.file.old}>
              {(side) => (
                <Image role={props.file.new ? 'before' : 'deleted'} side={side()} from={before()} />
              )}
            </Show>
            <Show when={props.file.new}>
              {(side) => (
                <Image
                  role={isSame() ? 'unchanged' : props.file.old ? 'after' : 'added'}
                  side={side()}
                  from={after()}
                />
              )}
            </Show>
          </div>
        }
      >
        <div class="image-frame over" ref={(element) => (frame = element)}>
          <img src={before()} alt={t.before} decoding="async" />
          <img src={after()} alt={t.after} decoding="async" />
        </div>
        <div class="image-slider">
          <label for={id}>{t.before}</label>
          <input
            id={id}
            type="range"
            min="0"
            max="100"
            value="50"
            aria-label={t.slider}
            onInput={(event) =>
              frame?.style.setProperty('--after', `${event.currentTarget.value}%`)
            }
          />
          <span>{t.after}</span>
        </div>
      </Show>
    </div>
  );
}

function Image(props: { role: keyof typeof ROLES; side: Side; from?: string }) {
  const [size, setSize] = createSignal('');
  const [isBroken, setBroken] = createSignal(false);
  const facts = () =>
    [
      ROLES[props.role].words,
      size(),
      props.side.size === undefined ? '' : sizeInWords(props.side.size),
      props.side.lfs ? t.withLfs : '',
    ]
      .filter(Boolean)
      .reduce((facts, next) => t.facts({ facts, next }));
  return (
    <figure>
      <div class="image-frame">
        <Show
          when={props.from && !isBroken()}
          fallback={<p>{props.side.lfs ? t.imageInLfs : t.noImage}</p>}
        >
          <img
            src={props.from}
            alt={ROLES[props.role].name({ path: props.side.path })}
            loading="lazy"
            decoding="async"
            onLoad={(event) => {
              const { naturalWidth, naturalHeight } = event.currentTarget;
              // A drawing in SVG need not have a size of its own.
              if (naturalWidth) setSize(`${naturalWidth} × ${naturalHeight}`);
            }}
            onError={() => setBroken(true)}
          />
        </Show>
      </div>
      <figcaption>{facts()}</figcaption>
    </figure>
  );
}
