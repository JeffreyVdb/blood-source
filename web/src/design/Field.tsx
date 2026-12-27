import { createSignal, Show } from 'solid-js';
import { Icon } from './Icon';

interface Props {
  /** The name in the form, and the id. */
  name: string;
  label: string;
  /** What a password manager puts here, as HTML's `autocomplete` calls it. */
  autocomplete: 'username' | 'current-password' | 'new-password';
  hint?: string;
  error?: string;
  /** Marks the field without words, when the error is at another one. */
  invalid?: boolean;
}

/** A line of text, with its hint or error below. Spelling help and capitals stay out of names. */
export function NameField(props: Props) {
  return (
    <div class="field">
      <label for={props.name}>{props.label}</label>
      <input
        class="input"
        id={props.name}
        name={props.name}
        type="text"
        autocomplete={props.autocomplete}
        autocapitalize="none"
        autocorrect="off"
        spellcheck="false"
        aria-invalid={props.error || props.invalid ? 'true' : undefined}
        aria-describedby={`${props.name}-note`}
      />
      <Note {...props} />
    </div>
  );
}

/** A password, which people can look at while they type. */
export function PasswordField(props: Props) {
  const [shown, setShown] = createSignal(false);
  return (
    <div class="field">
      <label for={props.name}>{props.label}</label>
      <input
        class="input"
        id={props.name}
        name={props.name}
        type={shown() ? 'text' : 'password'}
        autocomplete={props.autocomplete}
        autocapitalize="none"
        autocorrect="off"
        spellcheck="false"
        aria-invalid={props.error || props.invalid ? 'true' : undefined}
        aria-describedby={`${props.name}-note`}
      />
      <Note {...props} />
      <label class="check">
        <input type="checkbox" onChange={(event) => setShown(event.currentTarget.checked)} />
        Show password
      </label>
    </div>
  );
}

function Note(props: Pick<Props, 'name' | 'hint' | 'error'>) {
  return (
    <div class="note" id={`${props.name}-note`} role="alert">
      <Show when={props.error} fallback={<p class="hint">{props.hint}</p>}>
        <p class="error">
          <Icon name="issue" />
          {props.error}
        </p>
      </Show>
    </div>
  );
}
