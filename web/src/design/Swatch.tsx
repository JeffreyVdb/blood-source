import { createEffect } from 'solid-js';

/**
 * A colour that people have chosen, for a label or a column. It stands beside words in our own
 * colours and never below them, so it can be any colour and the words stay readable.
 */
export function Swatch(props: {
  /** Six hexadecimal digits. Anything else shows an empty form. */
  color: string;
}) {
  let element: HTMLElement | undefined;
  createEffect(
    () => props.color,
    (color) => {
      const ink = /^[0-9a-f]{6}$/i.test(color) ? `#${color}` : 'transparent';
      element?.style.setProperty('background-color', ink);
    },
  );
  return <span ref={(it) => (element = it)} class="swatch" aria-hidden="true" />;
}
