import { createSignal } from 'solid-js';
import { remember, remembered } from '../../app/actions';

/** Whether the files stand beside a file. The choice is remembered in this browser. */

const KEY = 'blood-source.files-hidden';
const [shown, setShown] = createSignal(remembered(KEY) === null);
export { shown as filesShown };

export function showFiles(on: boolean) {
  setShown(on);
  remember(KEY, on ? null : '1');
}

/** There is room for them beside a file. On anything narrower they open above it. */
const query = window.matchMedia?.('(min-width: 1000px)');
const [wide, setWide] = createSignal(query?.matches ?? true);
query?.addEventListener('change', () => setWide(query.matches));
export { wide as isWide };
