import type { JSX } from '@solidjs/web';
import { createSignal } from 'solid-js';
import * as t from '#texts/fields';
import { createForm } from '../app/form';
import { Dialog } from './Dialog';
import { FormError, SendButton, TextField } from './Field';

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
        : { at: 'confirm', text: t.notTheName({ name: props.name }) },
    send: () => props.act(),
  });
  return (
    <Dialog title={props.title} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} onInput={(event) => setTyped(valueOf(event))} novalidate>
        <FormError text={at('form')} />
        <div>{props.children}</div>
        <TextField
          name="confirm"
          label={t.typeToConfirm({ name: props.name })}
          error={at('confirm')}
        />
        <div class="choices">
          <SendButton busy={busy()} disabled={typed().trim() !== props.name}>
            {props.action}
          </SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {t.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

const valueOf = (event: InputEvent) => (event.target as HTMLInputElement).value;
