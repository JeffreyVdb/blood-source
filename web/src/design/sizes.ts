import { createEffect } from 'solid-js';

/**
 * A `ref` that keeps CSS properties of an element up to date: `{ lines: 3 }` sets `--lines`. Set
 * by a script they are fine for the content policy, which forbids `style` in markup.
 */
export function sizes(values: () => Record<string, number>) {
  let element: HTMLElement | undefined;
  createEffect(values, (now) => {
    for (const [name, value] of Object.entries(now))
      element?.style.setProperty(`--${name}`, String(value));
  });
  return (it: HTMLElement) => void (element = it);
}
