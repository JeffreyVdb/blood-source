import { createSignal, For } from 'solid-js';
import * as t from '#texts/common';
import { Icon } from './Icon';

interface Toast {
  id: number;
  words: string;
}

const SHOWN_MS = 6000;
const [toasts, setToasts] = createSignal<readonly Toast[]>([]);
let count = 0;

/**
 * Says for a moment that something was done, when the page itself does not show it. Errors don't
 * belong here: they stay where they happened until they are read.
 */
export function toast(words: string) {
  const id = (count += 1);
  setToasts((all) => [...all.slice(-2), { id, words }]);
  setTimeout(() => close(id), SHOWN_MS);
}

const close = (id: number) => setToasts((all) => all.filter((toast) => toast.id !== id));

/** The place for them. It is there once, in the frame. */
export function Toasts() {
  return (
    <div class="toasts" role="status">
      <For each={toasts()}>
        {(toast) => (
          <div class="toast on-clot float">
            <Icon name="check" />
            <p>{toast.words}</p>
            <button
              class="icon-button"
              type="button"
              aria-label={t.close}
              onClick={() => close(toast.id)}
            >
              <Icon name="close" />
            </button>
          </div>
        )}
      </For>
    </div>
  );
}
