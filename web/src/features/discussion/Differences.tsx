import { createMemo, For, Show } from 'solid-js';
import * as t from '#texts/discussion';
import { differences, shortened, type Line } from './differences';

const SIGNS = { same: '', added: '+', removed: '−' };
const CLASSES = { same: undefined, added: 'add', removed: 'del' };

/** What differs between two texts, line by line. Long parts that are the same are left out. */
export function Differences(props: { before: string; after: string; label: string }) {
  const lines = createMemo(() => shortened(differences(props.before, props.after)));
  return (
    <Show when={props.before !== props.after} fallback={<p class="muted">{t.sameText}</p>}>
      <div class="text-diff" role="region" aria-label={props.label} tabindex="0">
        <For each={lines()} keyed={false}>
          {(line) => (
            <Show
              when={asLine(line())}
              fallback={<p class="text-diff-gap">{t.sameLines({ count: line() as number })}</p>}
            >
              {(now) => (
                <p class={CLASSES[now().kind]}>
                  <span aria-hidden="true">{SIGNS[now().kind]}</span>
                  <Show when={now().kind !== 'same'}>
                    <span class="sr">{now().kind === 'added' ? t.addedLine : t.removedLine}</span>
                  </Show>
                  <bdi>{now().text || '\u00a0'}</bdi>
                </p>
              )}
            </Show>
          )}
        </For>
      </div>
    </Show>
  );
}

const asLine = (part: Line | number) => (typeof part === 'number' ? undefined : part);
