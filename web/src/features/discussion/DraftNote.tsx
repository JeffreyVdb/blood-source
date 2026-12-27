import { Show } from 'solid-js';
import * as t from '#texts/writing';
import { Time } from '../../design/Time';
import type { createDraft } from './draft-form';

/** Says that a text is from last time, and offers to throw it away. */
export function DraftNote(props: { draft: ReturnType<typeof createDraft> }) {
  return (
    <div role="status">
      <Show when={props.draft.restored()}>
        {(draft) => (
          <p class="draft-note small">
            <span>
              {t.fromLastTime({ time: () => <Time at={new Date(draft().at).toISOString()} /> })}
            </span>
            <button class="as-link" type="button" onClick={() => props.draft.discard()}>
              {t.discard}
            </button>
          </p>
        )}
      </Show>
    </div>
  );
}
