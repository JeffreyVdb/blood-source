import type { JSX } from '@solidjs/web';
import { createEffect, onSettled, Show, type ParentProps } from 'solid-js';
import { useRepo } from './repo';

/** A name, and so the same in every language. */
export const PRODUCT = 'Blood Source';

/** Whether somebody came here by a link, and not by a load of the browser. */
let hasNavigated = false;
export const navigated = () => (hasNavigated = true);

/**
 * A page: its heading and content, and its name in the title of the browser. In a repository the
 * title of the browser also says which one. These are names beside each other, not a sentence.
 */
export function Page(
  props: ParentProps<{
    title: string;
    /** `hidden` is only for screen readers. With `own`, the page has a `<Heading>` in itself. */
    heading?: 'hidden' | 'own';
  }>,
) {
  const { repo } = useRepo();
  createEffect(
    () => {
      const now = repo();
      const name = now && `${now.owner}/${now.name}`;
      return name && name !== props.title ? `${props.title}, ${name}` : props.title;
    },
    (title) => {
      document.title = `${title}: ${PRODUCT}`;
    },
  );

  return (
    <>
      <Show when={props.heading !== 'own'}>
        <Heading class={['page-title', { sr: props.heading === 'hidden' }]}>{props.title}</Heading>
      </Show>
      {props.children}
    </>
  );
}

/** The one heading of a page. It gets the focus when somebody arrives. */
export function Heading(props: ParentProps<{ class?: JSX.ClassValue }>) {
  let heading: HTMLElement | undefined;
  onSettled(() => {
    // The heading of the page's shape had the focus, and is gone now.
    const now = document.activeElement;
    if (hasNavigated && (!now || now === document.body)) heading?.focus({ preventScroll: true });
  });
  return (
    <h1 ref={(element) => (heading = element)} class={props.class} tabindex="-1">
      {props.children}
    </h1>
  );
}
