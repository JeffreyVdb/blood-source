import { createSignal } from 'solid-js';

/**
 * Who has a picture, by name in lower case. No page says it with the people on it: `load-avatars.ts` asks once for all of
 * them, a moment after the page is there. Until then, and for everybody without a picture, there is a cell with initials.
 */
const [versions, setVersions] = createSignal<Readonly<Record<string, string>>>({});
export { setVersions };
const asked = new Set<string>();
let waiting: string[] = [];

/** The address of the picture of an account, or `undefined` as long as none is known. */
export function avatarOf(account: string): string | undefined {
  const key = account.toLowerCase();
  if (!asked.has(key)) {
    asked.add(key);
    // A little later, so that all lists of a page are there.
    if (waiting.push(account) === 1) setTimeout(ask, 40);
  }
  const version = versions()[key];
  return version && `/avatars/${encodeURIComponent(account)}?v=${version}`;
}

function ask() {
  const names = waiting;
  waiting = [];
  // Cells do as well if this fails. The next load of the page asks again.
  import('./load-avatars').then((it) => it.load(names)).catch(() => {});
}
