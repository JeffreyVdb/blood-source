import { For } from 'solid-js';

/** Keys as they look on the keyboard, for those who see them and those who hear them. */
export function Keys(props: { caps: string[] }) {
  return (
    <span class="keys">
      <For each={props.caps}>{(cap) => <kbd>{cap}</kbd>}</For>
    </span>
  );
}
