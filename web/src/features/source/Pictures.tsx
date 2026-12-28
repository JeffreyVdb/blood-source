import * as t from '#texts/source-pictures';
import { createMemo, createSignal, For, Show } from 'solid-js';
import type { Entry } from '../../api/shapes';
import { Icon } from '../../design/Icon';
import { sizeInWords } from '../../app/size';
import { isPicture } from './is-picture';

/** The longest side of the small copies, enough for a sharp screen. The server makes them. */
const EDGE = 320;
/** So many at a time. */
const PAGE = 60;

/** The pictures of a directory, some at a time. Each loads when it comes near the screen. */
export default function Pictures(props: { entries: Entry[]; base: string }) {
  const [most, setMost] = createSignal(PAGE);
  const all = createMemo(() => props.entries.filter(isPicture));
  return (
    <>
      <ul class="pictures">
        <For each={all().slice(0, most())}>
          {(entry) => <Preview entry={entry} base={props.base} />}
        </For>
      </ul>
      <Show when={all().length > most()}>
        <p class="tree-cut">
          {t.isCut({ shown: most(), count: all().length })}{' '}
          <button class="as-link" type="button" onClick={() => setMost((now) => now + PAGE)}>
            {t.more}
          </button>
        </p>
      </Show>
    </>
  );
}

function Preview(props: { entry: Entry; base: string }) {
  const [failed, setFailed] = createSignal(false);
  const link = () => props.entry.link ?? encodeURIComponent(props.entry.name);
  const size = () => sizeInWords(props.entry.size ?? 0);
  // The address of the directory is `/{owner}/{repo}/src/…`, and that of its files the same.
  const media = () => props.base.replace(/^(\/[^/]+\/[^/]+)\/src\//, '$1/media/');
  return (
    <li>
      <a href={`${props.base}/${link()}`} title={props.entry.name}>
        <span class="preview">
          <Show when={props.entry.large !== 'missing' && !failed()} fallback={<Icon name="file" />}>
            <img
              src={`${media()}/${link()}?preview=${EDGE}`}
              alt=""
              loading="lazy"
              decoding="async"
              onError={() => setFailed(true)}
            />
          </Show>
        </span>
        <span class="preview-name">{props.entry.name}</span>
        <span class="muted num">
          {props.entry.large === 'missing'
            ? t.missing
            : failed()
              ? t.noPreview({ size: size() })
              : size()}
        </span>
      </a>
    </li>
  );
}
