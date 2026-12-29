import type { JSX } from '@solidjs/web';
import { createUniqueId, Show } from 'solid-js';
import * as t from '#texts/repository-settings';
import { Icon } from '../../design/Icon';

/** Something that is on or off, with what that means. */
export function Tick(props: {
  name: string;
  on: boolean;
  words: string;
  hint?: JSX.Element;
  /** Why it does nothing at the moment, although it is on. */
  waits?: string;
  /** Nobody can change it now. A browser draws that so faintly that it is said in words too. */
  isFixed?: boolean;
  onChange?: (on: boolean) => void;
}) {
  const id = createUniqueId();
  // A screen reader says the name first, and the explanation only after it.
  const about = () =>
    [props.hint && `${id}-hint`, props.waits && `${id}-waits`].filter(Boolean).join(' ');
  return (
    <label class="choice">
      <input
        type="checkbox"
        name={props.name}
        checked={props.on}
        disabled={props.isFixed}
        aria-labelledby={`${id}-words`}
        aria-describedby={about() || undefined}
        onChange={(event) => props.onChange?.(event.currentTarget.checked)}
      />
      <span>
        <strong id={`${id}-words`}>{props.words}</strong>
        <Show when={props.isFixed}>
          <span class="muted" aria-hidden="true">
            {' '}
            {props.on ? t.isOn : t.isOff}
          </span>
        </Show>
        <Show when={props.hint}>
          <span class="hint" id={`${id}-hint`}>
            {props.hint}
          </span>
        </Show>
        <Show when={props.waits}>
          <span class="pill wait" id={`${id}-waits`}>
            <Icon name="wait" />
            {props.waits}
          </span>
        </Show>
      </span>
    </label>
  );
}
