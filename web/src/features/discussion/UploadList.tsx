import { For, Show } from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/writing';
import { sizeInWords } from '../../app/size';
import { Icon } from '../../design/Icon';
import type { createUploads } from './uploads';
import { WritingIcon } from './WritingIcon';

/** Below a field: the files that are on their way into it, and those that did not get there. */
export function UploadList(props: { of: ReturnType<typeof createUploads> }) {
  return (
    <Show when={props.of.all().length > 0}>
      <ul class="uploads" aria-label={t.uploads}>
        <For each={props.of.all()} keyed={(one) => one.id}>
          {(one) => (
            <li>
              <Show when={one().wrong} fallback={<WritingIcon name="attach" />}>
                <Icon name="issue" />
              </Show>
              <span class="upload-name">
                <bdi>{one().file.name}</bdi>{' '}
                <span class="muted small">{sizeInWords(one().file.size)}</span>
              </span>
              <Show
                when={one().wrong}
                fallback={
                  <progress
                    max={Math.max(one().file.size, 1)}
                    value={one().sent}
                    aria-label={t.uploading({ file: one().file.name })}
                  />
                }
              >
                {(words) => (
                  <p class="error" role="alert">
                    {words()}
                  </p>
                )}
              </Show>
              <Show when={one().wrong}>
                <button class="as-link" type="button" onClick={() => props.of.again(one())}>
                  {common.tryAgain}
                </button>
              </Show>
              <button
                class="icon-button"
                type="button"
                aria-label={t.leaveOut({ file: one().file.name })}
                title={t.leaveOut({ file: one().file.name })}
                onClick={() => props.of.leave(one())}
              >
                <Icon name="close" />
              </button>
            </li>
          )}
        </For>
      </ul>
    </Show>
  );
}
