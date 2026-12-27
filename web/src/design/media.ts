import { createSignal } from 'solid-js';

/** Whether the window fits a media query, as a signal. For what a style sheet can't decide. */
export function matches(query: string): () => boolean {
  if (typeof matchMedia === 'undefined') return () => false;
  const list = matchMedia(query);
  const [now, set] = createSignal(list.matches);
  list.addEventListener('change', () => set(list.matches));
  return now;
}

/** The same edge as in ui/blood.css. */
export const isPhone = matches('(max-width:640px)');
