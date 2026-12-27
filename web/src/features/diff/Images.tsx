import { createSignal, createUniqueId, Show } from 'solid-js';
import type { Repo } from '../../api/shapes';
import type { Diff, FileChange, Side } from '../../api/shapes-history';
import { encodePath, repoAddress } from '../../app/addresses';
import { sizeInWords } from '../../app/size';
import { isImage } from './place';

/** Where the bytes of a file are, as they were at a commit. */
const rawAddress = (repo: Repo, commit: string, side: Side) =>
  `${repoAddress(repo)}/raw/commit/${commit}/${side.link ?? encodePath(side.path)}`;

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
      ? rawAddress(props.repo, props.diff.base, props.file.old)
      : undefined;
  const after = () =>
    isImage(props.file.new) && props.file.new
      ? rawAddress(props.repo, props.diff.head, props.file.new)
      : undefined;
  const isSame = () => props.file.old?.id === props.file.new?.id;
  const both = () => (isSame() ? undefined : before() && after());

  return (
    <div class="images">
      <Show when={both()}>
        <div class="segments" role="group" aria-label="How to compare the images">
          <button
            type="button"
            aria-pressed={isOver() ? 'false' : 'true'}
            onClick={() => setOver(false)}
          >
            Side by side
          </button>
          <button
            type="button"
            aria-pressed={isOver() ? 'true' : 'false'}
            onClick={() => setOver(true)}
          >
            On top of each other
          </button>
        </div>
      </Show>
      <Show
        when={isOver() && both()}
        fallback={
          <div class="image-pair">
            <Show when={!isSame() && props.file.old}>
              {(side) => (
                <Image
                  words={props.file.new ? 'Before' : 'Deleted'}
                  side={side()}
                  from={before()}
                />
              )}
            </Show>
            <Show when={props.file.new}>
              {(side) => (
                <Image
                  words={isSame() ? 'Unchanged' : props.file.old ? 'After' : 'Added'}
                  side={side()}
                  from={after()}
                />
              )}
            </Show>
          </div>
        }
      >
        <div class="image-frame over" ref={(element) => (frame = element)}>
          <img src={before()} alt="Before" decoding="async" />
          <img src={after()} alt="After" decoding="async" />
        </div>
        <div class="image-slider">
          <label for={id}>Before</label>
          <input
            id={id}
            type="range"
            min="0"
            max="100"
            value="50"
            aria-label="How much of the image after the change is shown"
            onInput={(event) =>
              frame?.style.setProperty('--after', `${event.currentTarget.value}%`)
            }
          />
          <span>After</span>
        </div>
      </Show>
    </div>
  );
}

function Image(props: { words: string; side: Side; from?: string }) {
  const [size, setSize] = createSignal('');
  const [isBroken, setBroken] = createSignal(false);
  const facts = () =>
    [
      props.words,
      size(),
      props.side.size === undefined ? '' : sizeInWords(props.side.size),
      props.side.lfs ? 'stored with Git LFS' : '',
    ].filter(Boolean);
  return (
    <figure>
      <div class="image-frame">
        <Show
          when={props.from && !isBroken()}
          fallback={
            <p>
              {props.side.lfs
                ? 'The image is in Git LFS, and Git has only a pointer to it.'
                : 'This is no image that a browser can show.'}
            </p>
          }
        >
          <img
            src={props.from}
            alt={`${props.side.path}, ${props.words.toLowerCase()}`}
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
      <figcaption>{facts().join(', ')}</figcaption>
    </figure>
  );
}
