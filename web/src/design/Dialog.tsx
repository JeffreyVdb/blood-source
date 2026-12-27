import type { JSX } from '@solidjs/web';
import { createUniqueId, onSettled } from 'solid-js';
import * as t from '#texts/common';
import { Icon } from './Icon';

const FIELD = 'input:not([type=checkbox], [type=radio]), textarea, select';

/**
 * A window above the page, open for as long as it exists: put it into a `<Show>`. The browser
 * keeps the focus inside, closes it on Escape, and gives the focus back to where it was.
 */
export function Dialog(props: {
  title: string;
  onClose: () => void;
  /**
   * `top` sits near the upper edge and shows no title: for the palette. `side` is as high as the
   * window, at its left edge: for files on a phone.
   */
  kind?: 'top' | 'side';
  children: JSX.Element;
}) {
  const id = createUniqueId();
  let dialog: HTMLDialogElement | undefined;
  onSettled(() => {
    dialog?.showModal();
    // Typing goes into the first field. Without one, a screen reader begins at the title.
    const first = dialog?.querySelector<HTMLElement>(FIELD) ?? dialog?.querySelector('h2');
    first?.focus();
    // Closing it, and not only taking it away, is what gives the focus back.
    return () => dialog?.close();
  });

  return (
    <dialog
      ref={(element) => (dialog = element)}
      class={['dialog', 'sheet', 'float', 'on-serum', props.kind]}
      aria-labelledby={id}
      onCancel={(event) => {
        event.preventDefault();
        props.onClose();
      }}
      // The dialog itself is only hit beside its content: on the dark around it.
      onPointerDown={(event) => event.target === dialog && props.onClose()}
    >
      <div class="dialog-body">
        <header class={{ sr: props.kind === 'top' }}>
          <h2 class="title" id={id} tabindex="-1">
            {props.title}
          </h2>
          <button
            class="icon-button"
            type="button"
            aria-label={t.close}
            onClick={() => props.onClose()}
          >
            <Icon name="close" />
          </button>
        </header>
        {props.children}
      </div>
    </dialog>
  );
}

/** In a file of its own: it brings the code of forms, which most pages with a dialog don't need. */
