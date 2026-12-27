import { createEffect, createSignal } from 'solid-js';
import type { IconName } from '../design/Icon';

/**
 * Everything one can do without looking for it: the palette (Ctrl+K) lists all of it, the keyboard
 * runs what has `keys`, and the help sheet (?) is made from the same list. A page adds its own
 * with `useActions`, and they are gone when it is.
 */
export interface Action {
  words: string;
  /** The heading in the palette and the help sheet: 'This repository', 'Go to', … */
  group: string;
  icon?: IconName;
  /** `t`, `?`, two after each other such as `g c`, or with Ctrl (Cmd on a Mac) such as `mod+k`. */
  keys?: string;
  /** The address it leads to, or what it does. */
  to?: string;
  run?: () => void;
  /** Only for the keyboard and the help sheet: the palette has it in another form. */
  unlisted?: boolean;
}

const [sets, setSets] = createSignal<readonly (readonly Action[])[]>([]);

/** All actions, those of the page first. */
export const allActions = (): Action[] => sets().flat();

/** Adds actions for as long as the component is there. */
export function useActions(actions: () => Action[]) {
  createEffect(actions, (list) => {
    setSets((all) => [list, ...all]);
    return () => setSets((all) => all.filter((other) => other !== list));
  });
}

const SINGLE_KEYS_OFF = 'blood-source.single-keys-off';
const [singleKeys, setSingle] = createSignal(remembered(SINGLE_KEYS_OFF) === null);
/** Whether keys without Ctrl do something. Speech input and shaky hands press them by accident. */
export { singleKeys };

export function setSingleKeys(on: boolean) {
  setSingle(on);
  remember(SINGLE_KEYS_OFF, on ? null : '1');
}

/** Storage can be forbidden. Then nothing is remembered. */
export function remembered(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
export function remember(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // As if it had been a new visit.
  }
}

/** How long the second key of `g c` may take. */
const BETWEEN_KEYS_MS = 1500;

/** Runs actions by their keys. `perform` follows `to`. Returns how to stop listening. */
export function listenForKeys(perform: (action: Action) => void): () => void {
  let first = '';
  let at = 0;
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.defaultPrevented || event.isComposing || event.altKey) return;
    // A dialog has keys of its own. What is behind it can't be used, also not by keyboard.
    if (document.querySelector('dialog[open]')) return;
    const mod = event.ctrlKey || event.metaKey;
    const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
    if (!mod && (isTyping(event.target) || !singleKeys() || key.length > 1)) return;
    const pressed = mod ? `mod+${key}` : key;
    const pair = performance.now() - at < BETWEEN_KEYS_MS ? `${first} ${pressed}` : '';
    const actions = allActions();
    const action =
      (pair && actions.find((a) => a.keys === pair)) || actions.find((a) => a.keys === pressed);
    first = '';
    if (action) {
      event.preventDefault();
      if (!event.repeat) perform(action);
    } else if (!mod) {
      first = pressed;
      at = performance.now();
    }
  };
  window.addEventListener('keydown', onKeyDown);
  return () => window.removeEventListener('keydown', onKeyDown);
}

const NO_TEXT = ['button', 'checkbox', 'radio', 'submit', 'reset', 'range', 'color', 'file'];

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target instanceof HTMLInputElement) return !NO_TEXT.includes(target.type);
  return target.isContentEditable || target.matches('textarea, select');
}

const isMac = () => /Mac|iPhone|iPad/.test(navigator.platform);

/** The keys as they are on the keyboard: `mod+k` is Ctrl and K, or ⌘ and K. */
export function keyCaps(keys: string): string[] {
  return keys
    .split(/[ +]/)
    .map((key) =>
      key === 'mod' ? (isMac() ? '⌘' : 'Ctrl') : key.length === 1 ? key.toUpperCase() : key,
    );
}
