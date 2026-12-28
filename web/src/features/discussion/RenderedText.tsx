import { createEffect, createSignal, Show } from 'solid-js';
import * as t from '#texts/discussion';
import { inWords } from '../../api/client';
import type { Image } from '../../api/shapes-source';
import { Icon } from '../../design/Icon';
import { Markdown } from '../source/Markdown';
import './discussion.css';

/**
 * Markdown that the server has rendered. With `onTick`, the boxes in it can be ticked: it gets the
 * number of the box, as the server counts them, and fails if that did not work.
 */
export function RenderedText(props: {
  html: string;
  /** Pictures in it whose size is known. */
  images?: Image[];
  onTick?: (task: number, done: boolean) => Promise<unknown>;
}) {
  let box!: HTMLDivElement;
  let last: number | undefined;
  const [wrong, setWrong] = createSignal<string>();

  const boxes = () => [
    ...box.querySelectorAll<HTMLInputElement>(
      '.task > input[data-task], .task > p:first-child > input[data-task]',
    ),
  ];
  const tick = async (input: HTMLInputElement) => {
    const act = props.onTick;
    if (!act) return;
    const done = input.checked;
    last = Number(input.dataset.task);
    setWrong(undefined);
    // One after the other: each answer brings a new version of the text.
    for (const one of boxes()) one.setAttribute('aria-disabled', 'true');
    try {
      await act(last, done);
    } catch (error) {
      if (input.isConnected) input.checked = !done;
      setWrong(inWords(error));
    }
    for (const one of boxes()) one.removeAttribute('aria-disabled');
  };
  /** After the boxes got their names in <Rendered>, which comes before it. */
  const Boxes = () => {
    createEffect(
      () => ({ html: props.html, may: props.onTick !== undefined }),
      ({ may }) => {
        for (const input of boxes()) {
          input.disabled = !may;
          if (!may) continue;
          const words = input.parentElement?.cloneNode(true) as HTMLElement;
          for (const inner of words.querySelectorAll('ul, ol')) inner.remove();
          input.setAttribute('aria-label', words.textContent.trim() || t.task);
        }
        // The new text has new boxes. Whoever ticked one with the keyboard is still there.
        if (last !== undefined && document.activeElement === document.body)
          boxes()
            .find((input) => Number(input.dataset.task) === last)
            ?.focus({ preventScroll: true });
        last = undefined;
      },
    );
    return null;
  };

  return (
    <div
      ref={(element) => (box = element)}
      class={['rendered-text', { ticking: props.onTick !== undefined }]}
      onClick={(event) => {
        const target = event.target;
        if (target instanceof HTMLInputElement && target.ariaDisabled === 'true')
          event.preventDefault();
      }}
      onChange={(event) => {
        if (event.target instanceof HTMLInputElement) void tick(event.target);
      }}
    >
      <Markdown html={props.html} images={props.images} />
      <Boxes />
      <Show when={wrong()}>
        {(words) => (
          <p class="error" role="alert">
            <Icon name="issue" />
            {words()}
          </p>
        )}
      </Show>
    </div>
  );
}
