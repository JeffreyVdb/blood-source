import type { JSX } from '@solidjs/web';
import { Show } from 'solid-js';

/** Something that is on or off, with what that means. */
export function Tick(props: { name: string; on: boolean; words: string; hint?: JSX.Element }) {
  return (
    <label class="choice">
      <input type="checkbox" name={props.name} checked={props.on} />
      <span>
        <strong>{props.words}</strong>
        <Show when={props.hint}>
          <span class="hint">{props.hint}</span>
        </Show>
      </span>
    </label>
  );
}
