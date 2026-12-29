import type { JSX } from '@solidjs/web';
import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/fields';
import { Icon } from './Icon';

interface Props {
  /** The name in the form, and the id. */
  name: string;
  label: string;
  hint?: string;
  error?: string;
  /** Marks the field without words, when the error is at another one. */
  invalid?: boolean;
  /** What it begins with. The form reads what is in it when it is sent. */
  value?: string;
}

interface NameProps extends Props {
  /** What a password manager puts here, as HTML's `autocomplete` calls it. `off` for nothing. */
  autocomplete: 'username' | 'current-password' | 'new-password' | 'off';
}

const invalid = (error?: string, isInvalid?: boolean) => (error || isInvalid ? 'true' : undefined);

/** A line of text, such as a description or an address. */
export function TextField(
  props: Props & {
    type?: 'text' | 'url' | 'email' | 'search';
    placeholder?: string;
    /** The id of a `<datalist>` with what could go here. */
    list?: string;
    /** A name or an address: no spelling help, and no capital at the beginning. */
    exact?: boolean;
  },
) {
  return (
    <div class="field">
      <label for={props.name}>{props.label}</label>
      <input
        class="input"
        id={props.name}
        name={props.name}
        type={props.type ?? 'text'}
        placeholder={props.placeholder}
        defaultValue={props.value ?? ''}
        autocomplete="off"
        list={props.list}
        dir={props.exact ? undefined : 'auto'}
        autocapitalize={props.exact ? 'none' : undefined}
        spellcheck={props.exact ? 'false' : undefined}
        aria-invalid={invalid(props.error, props.invalid)}
        aria-describedby={`${props.name}-note`}
      />
      <Note {...props} />
    </div>
  );
}

/** Several lines of text, such as an SSH key. */
export function TextArea(props: Props & { rows?: number; code?: boolean }) {
  return (
    <div class="field">
      <label for={props.name}>{props.label}</label>
      <textarea
        class={['input', { mono: props.code }]}
        id={props.name}
        name={props.name}
        rows={props.rows ?? 4}
        dir={props.code ? undefined : 'auto'}
        defaultValue={props.value ?? ''}
        spellcheck={props.code ? 'false' : undefined}
        // As for a line of text, and because it can be a secret.
        autocomplete="off"
        aria-invalid={invalid(props.error, props.invalid)}
        aria-describedby={`${props.name}-note`}
      />
      <Note {...props} />
    </div>
  );
}

/** One of a few. For two or three with explanations, use `Choices`. */
export function SelectField(props: Props & { options: { value: string; words: string }[] }) {
  return (
    <div class="field">
      <label for={props.name}>{props.label}</label>
      <select
        class="input"
        id={props.name}
        name={props.name}
        aria-invalid={invalid(props.error, props.invalid)}
        aria-describedby={`${props.name}-note`}
      >
        <For each={props.options}>
          {(option) => (
            <option value={option.value} selected={option.value === props.value}>
              {option.words}
            </option>
          )}
        </For>
      </select>
      <Note {...props} />
    </div>
  );
}

/** One of a few, each with what it means: who can see a repository, for example. */
export function Choices(
  props: Props & {
    options: { value: string; words: string; hint?: string }[];
    /** Its heading says the same: the label is for screen readers only. */
    hideLabel?: boolean;
  },
) {
  return (
    <fieldset class="choices-field" aria-describedby={`${props.name}-note`}>
      <legend class={{ sr: props.hideLabel }}>{props.label}</legend>
      <For each={props.options}>
        {(option) => (
          <label class="choice">
            <input
              type="radio"
              name={props.name}
              value={option.value}
              checked={option.value === props.value}
            />
            <span>
              <strong>{option.words}</strong>
              <Show when={option.hint}>
                <span class="hint">{option.hint}</span>
              </Show>
            </span>
          </label>
        )}
      </For>
      <Note {...props} />
    </fieldset>
  );
}

/** The name of an account, repository or branch. Spelling help and capitals stay out of it. */
export function NameField(props: NameProps) {
  return (
    <div class="field">
      <label for={props.name}>{props.label}</label>
      <input
        class="input"
        id={props.name}
        name={props.name}
        type="text"
        defaultValue={props.value ?? ''}
        autocomplete={props.autocomplete}
        autocapitalize="none"
        autocorrect="off"
        spellcheck="false"
        aria-invalid={invalid(props.error, props.invalid)}
        aria-describedby={`${props.name}-note`}
      />
      <Note {...props} />
    </div>
  );
}

/** A password, which people can look at while they type. */
export function PasswordField(
  props: NameProps & {
    /** The words at the box that shows it, for a secret that is no password. */
    show?: string;
  },
) {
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
        aria-invalid={invalid(props.error, props.invalid)}
        aria-describedby={`${props.name}-note`}
      />
      <Note {...props} />
      <label class="check">
        <input type="checkbox" onChange={(event) => setShown(event.currentTarget.checked)} />
        {props.show ?? t.showPassword}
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

/** A place for an error about a whole form. It is there from the start, so that it is read out. */
export function FormError(props: { text?: string }) {
  return (
    <div role="alert">
      <Show when={props.text}>
        <div class="notice fail on-clot">
          <Icon name="issue" />
          <p>{props.text}</p>
        </div>
      </Show>
    </div>
  );
}

/** The button that sends a form. While that takes, it turns and does nothing. */
export function SendButton(props: {
  busy: boolean;
  quiet?: boolean;
  disabled?: boolean;
  children: JSX.Element;
}) {
  return (
    <button
      class={['button', { quiet: props.quiet }]}
      type="submit"
      disabled={props.disabled}
      aria-busy={props.busy ? 'true' : 'false'}
    >
      <Show when={props.busy}>
        <Icon name="wait" />
      </Show>
      {props.children}
    </button>
  );
}
