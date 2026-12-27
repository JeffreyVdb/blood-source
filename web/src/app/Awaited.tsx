import { Show, type ParentProps } from 'solid-js';
import * as t from '#texts/common';
import type { Later } from '../api/patient';

/** Says that something is still being looked for, or why it did not come, with a way to try again. */
export function Awaited(props: ParentProps<{ later: Later }>) {
  return (
    <Show when={props.later.wrong()} fallback={props.children}>
      {(wrong) => (
        <>
          {wrong()}{' '}
          <button class="as-link" type="button" onClick={() => props.later.again()}>
            {t.tryAgain}
          </button>
        </>
      )}
    </Show>
  );
}
