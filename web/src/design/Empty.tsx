import type { JSX } from '@solidjs/web';

/** Nothing here yet: an empty vessel, and what to do about it. Not for a search without results. */
export function Empty(props: { title: string; children?: JSX.Element }) {
  return (
    <section class="sheet empty on-scarlet">
      <h2 class="headline">{props.title}</h2>
      {props.children}
    </section>
  );
}
