import { createSignal } from 'solid-js';

/** Who has a picture, by name in lower case. The first request collects the names on the page. */
const [versions, setVersions] = createSignal<ReadonlyMap<string, string>>(new Map());
export { setVersions };

/** Check the age of the names still on screen after a change of page, or after a failed request. */
export function checkPictures() {
  setVersions((now) => new Map(now));
}

/** The address of the picture of an account, or `undefined` as long as none is known. */
export function avatarOf(account: string): string | undefined {
  const key = account.toLowerCase();
  import('./load-avatars').then((it) => it.queue(key)).catch(() => {});
  const version = versions().get(key);
  return version && `/avatars/${encodeURIComponent(account)}?v=${version}`;
}
