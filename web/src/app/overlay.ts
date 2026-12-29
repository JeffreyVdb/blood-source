import { createSignal } from 'solid-js';

/** What lies above the page and belongs to all of them: at most one at a time. */
export const [overlay, setOverlay] = createSignal<
  'palette' | 'help' | 'font' | 'appearance' | undefined
>();
