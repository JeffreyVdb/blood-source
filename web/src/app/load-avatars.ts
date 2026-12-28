import { getJson } from '../api/client';
import { setVersions } from './avatars';

/** The server takes 200 names, and an address has to stay short. */
const AT_ONCE = 80;

/** Asks who of these has a picture. */
export async function load(names: string[]) {
  const all = names.filter(Boolean);
  for (let at = 0; at < all.length; at += AT_ONCE) {
    const some = all.slice(at, at + AT_ONCE);
    const found = await getJson(
      `/api/blood-source/v1/avatars?names=${some.map(encodeURIComponent).join(',')}`,
      { read: (json) => json as Record<string, string> },
    );
    setVersions((now) => {
      const next = { ...now };
      for (const name of some) delete next[name.toLowerCase()];
      for (const [name, version] of Object.entries(found)) next[name.toLowerCase()] = version;
      return next;
    });
  }
}
