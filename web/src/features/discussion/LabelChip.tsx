import { createEffect, For, Show } from 'solid-js';
import type { LabelLine } from '../../api/shapes-issues';
import './discussion.css';

type Named = Pick<LabelLine, 'name' | 'color'> & { description?: string };

/**
 * A label: its name, with its colour beside it. People choose any colour, so no words stand on it.
 * With `to` it is a link, to the list of what has it.
 */
export function LabelChip(props: { label: Named; to?: string }) {
  const content = () => (
    <>
      <LabelColor color={props.label.color} />
      <span dir="auto">{props.label.name}</span>
    </>
  );
  return (
    <Show
      when={props.to}
      fallback={
        <span class="chip" title={props.label.description || undefined}>
          {content()}
        </span>
      }
    >
      {(to) => (
        <a class="chip" href={to()} title={props.label.description || undefined}>
          {content()}
        </a>
      )}
    </Show>
  );
}

/** The labels of an issue, one after the other. */
export function LabelChips(props: { labels: Named[]; to?: (label: Named) => string }) {
  return (
    <Show when={props.labels.length > 0}>
      <span class="chips">
        <For each={props.labels} keyed={(label) => label.name}>
          {(label) => <LabelChip label={label()} to={props.to?.(label())} />}
        </For>
      </span>
    </Show>
  );
}

/** The colour of a label as a drop. Six hexadecimal digits; anything else is an empty one. */
export function LabelColor(props: { color: string }) {
  let drop: HTMLElement | undefined;
  createEffect(
    () => props.color,
    (color) => {
      const ink = /^[0-9a-f]{6}$/i.test(color) ? `#${color}` : 'transparent';
      drop?.style.setProperty('background-color', ink);
    },
  );
  return <span ref={(element) => (drop = element)} class="label-color" aria-hidden="true" />;
}
