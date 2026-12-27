import type { JSX } from '@solidjs/web';
import {
  createEffect,
  createMemo,
  createSignal,
  createUniqueId,
  For,
  onSettled,
  Show,
} from 'solid-js';
import { usePreloadRoute } from '@solidjs/router';
import * as t from '#texts/common';
import { Icon } from './Icon';

/** Something to pick: where it leads, or what it does. */
export interface Choice {
  id: string;
  to?: string;
  run?: () => void;
  content: JSX.Element;
}

export interface ChoiceGroup {
  name: string;
  choices: Choice[];
}

/** Resting on a choice with the arrow keys fetches its page, as resting on a link does. */
const REST_MS = 80;

/**
 * A field to type in, with what fits below it. The arrow keys go through the list while the focus
 * stays in the field, Enter takes the marked one, and a click works like on any link. The palette,
 * going to a file and switching branches are made of it.
 */
export function Picker(props: {
  /** The name of the field. */
  label: string;
  placeholder: string;
  text: string;
  onText: (text: string) => void;
  groups: ChoiceGroup[];
  onPick: (choice: Choice) => void;
  /** What stands there when nothing fits. */
  none: JSX.Element;
  /** Why the search failed, and a way to try again. It stands there also when something fits. */
  failed?: { wrong: () => string | undefined; again: () => void };
  /** An answer is on its way. The list from before stays, and Enter waits for the new one. */
  busy?: boolean;
}) {
  const id = createUniqueId();
  const preload = usePreloadRoute();
  let field: HTMLInputElement | undefined;
  let list: HTMLElement | undefined;
  const groups = createMemo(() => props.groups);
  const flat = createMemo(() => groups().flatMap((group) => group.choices));
  // The marked one is remembered by what it is, so that it stays when others come and go.
  const [marked, setMarked] = createSignal<{ text: string; id: string }>();
  const at = createMemo(() => {
    const now = marked();
    const found = now?.text === props.text ? flat().findIndex((c) => c.id === now.id) : -1;
    return Math.max(0, found);
  });
  const current = () => flat()[at()];
  /** Somebody went to it with the arrow keys since typing. */
  const isChosen = () => marked()?.text === props.text && marked()?.id === current()?.id;

  onSettled(() => field?.focus());
  const rest = () => ({ choice: current(), moved: marked() !== undefined });
  createEffect(rest, ({ choice, moved }) => {
    if (!choice) return;
    list?.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' });
    const { to } = choice;
    if (!to || !moved) return;
    const timer = setTimeout(() => preload(to, { preloadData: true }), REST_MS);
    return () => clearTimeout(timer);
  });

  const go = (to: number) => {
    const all = flat();
    const next = all[(to + all.length) % all.length];
    if (next) setMarked({ text: props.text, id: next.id });
  };
  const take = (choice: Choice, isAside: boolean) => {
    if (isAside && choice.to) window.open(choice.to, '_blank', 'noopener');
    else props.onPick(choice);
  };
  // Enter came before the answer to what was typed. Until then the list is about other words.
  let early: { text: string; isAside: boolean } | undefined;
  createEffect(
    () => ({ busy: props.busy, text: props.text, choice: current() }),
    ({ busy, text, choice }) => {
      if (early?.text !== text) early = undefined;
      if (busy || !early) return;
      const { isAside } = early;
      early = undefined;
      if (choice) take(choice, isAside);
    },
  );
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.isComposing) return;
    const steps: Record<string, number> = {
      ArrowDown: at() + 1,
      ArrowUp: at() - 1,
      PageDown: Math.min(at() + 10, flat().length - 1),
      PageUp: Math.max(at() - 10, 0),
    };
    const step = steps[event.key];
    const choice = current();
    if (step !== undefined) {
      event.preventDefault();
      early = undefined;
      go(step);
    } else if (event.key === 'Enter') {
      event.preventDefault();
      const isAside = event.ctrlKey || event.metaKey;
      if (props.busy && !isChosen()) early = { text: props.text, isAside };
      else if (choice) take(choice, isAside);
    }
  };

  return (
    <div class="picker">
      <div class="picker-field">
        <Icon name="search" />
        <input
          ref={(element) => (field = element)}
          type="text"
          role="combobox"
          aria-label={props.label}
          aria-expanded="true"
          aria-controls={`${id}-list`}
          aria-autocomplete="list"
          aria-activedescendant={current() ? `${id}-${at()}` : undefined}
          placeholder={props.placeholder}
          value={props.text}
          autocomplete="off"
          autocapitalize="none"
          autocorrect="off"
          spellcheck="false"
          onInput={(event) => props.onText(event.currentTarget.value)}
          onKeyDown={onKeyDown}
        />
      </div>
      <div
        class="picker-list"
        ref={(element) => (list = element)}
        id={`${id}-list`}
        role="listbox"
        aria-label={props.label}
        aria-busy={props.busy ? 'true' : 'false'}
      >
        <For each={groups()} keyed={(group) => group.name}>
          {(group) => (
            <Show when={group().choices.length > 0}>
              <div role="group" aria-label={group().name || undefined}>
                <Show when={group().name}>
                  <div class="picker-group" aria-hidden="true">
                    {group().name}
                  </div>
                </Show>
                <For each={group().choices} keyed={(choice) => choice.id}>
                  {(choice) => {
                    const place = () => flat().findIndex((c) => c.id === choice().id);
                    return (
                      <a
                        class="picker-choice"
                        id={`${id}-${place()}`}
                        role="option"
                        tabindex="-1"
                        aria-selected={place() === at() ? 'true' : 'false'}
                        href={choice().to}
                        onClick={(event) => {
                          if (event.ctrlKey || event.metaKey || event.shiftKey) return;
                          event.preventDefault();
                          props.onPick(choice());
                        }}
                        // The field keeps the focus, and with it the keyboard.
                        onMouseDown={(event) => event.preventDefault()}
                      >
                        {choice().content}
                      </a>
                    );
                  }}
                </For>
              </div>
            </Show>
          )}
        </For>
      </div>
      {/* Beside the list, because a list may only hold choices. */}
      <div role="status" class="picker-none">
        <Show
          when={props.failed?.wrong()}
          fallback={<Show when={flat().length === 0 && !props.busy}>{props.none}</Show>}
        >
          {(wrong) => (
            <p>
              {wrong()}{' '}
              <button class="as-link" type="button" onClick={() => props.failed?.again()}>
                {t.tryAgain}
              </button>
            </p>
          )}
        </Show>
      </div>
    </div>
  );
}
