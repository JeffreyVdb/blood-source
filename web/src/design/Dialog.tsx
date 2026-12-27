import type { JSX } from '@solidjs/web';
import { createSignal, createUniqueId, onSettled } from 'solid-js';
import { FormError, SendButton, TextField } from './Field';
import { createForm } from '../app/form';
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
            aria-label="Close"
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

/**
 * Asks before something that can't be undone, by the name of what it is about. `act` does it and
 * fails with an ApiError. Closing it afterwards is up to `act`, which usually goes elsewhere.
 */
export function ConfirmByName(props: {
  title: string;
  /** What has to be typed, such as `ada/engine`. */
  name: string;
  /** What will happen, in full. */
  children: JSX.Element;
  /** The words on the button: 'Delete this repository'. */
  action: string;
  act: () => Promise<unknown>;
  onClose: () => void;
}) {
  const [typed, setTyped] = createSignal('');
  const { busy, at, submit } = createForm<'confirm'>({
    check: ({ confirm }) =>
      confirm.trim() === props.name
        ? undefined
        : { at: 'confirm', text: `This is not the name. Type ${props.name}` },
    send: () => props.act(),
  });
  return (
    <Dialog title={props.title} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} onInput={(event) => setTyped(valueOf(event))} novalidate>
        <FormError text={at('form')} />
        <div>{props.children}</div>
        <TextField name="confirm" label={`Type ${props.name} to confirm`} error={at('confirm')} />
        <div class="choices">
          <SendButton busy={busy()} disabled={typed().trim() !== props.name}>
            {props.action}
          </SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            Cancel
          </button>
        </div>
      </form>
    </Dialog>
  );
}

const valueOf = (event: InputEvent) => (event.target as HTMLInputElement).value;
