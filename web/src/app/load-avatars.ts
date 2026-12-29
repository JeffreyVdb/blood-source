import { getJson } from '../api/client';
import { checkPictures, setVersions } from './avatars';

/** The server takes 200 names, and an address has to stay short. */
const AT_ONCE = 80;
const waiting = new Set<string>();
const latest = new Map<string, { until: number }>();

export function queue(key: string) {
  if (!key || (latest.get(key)?.until ?? 0) > Date.now() || waiting.has(key)) return;
  waiting.add(key);
  if (waiting.size === 1) setTimeout(ask, 40);
}

function ask() {
  const names = [...waiting];
  waiting.clear();
  for (let at = 0; at < names.length; at += AT_ONCE) {
    void load(names.slice(at, at + AT_ONCE));
  }
}

/** A change takes precedence over a request already on its way, including one still waiting. */
export function changedPicture(account: string) {
  const key = account.toLowerCase();
  waiting.delete(key);
  return load([key]);
}

async function load(names: string[]) {
  const request = { until: Infinity };
  for (const key of names) latest.set(key, request);
  try {
    const found = await getJson(
      `/api/blood-source/v1/avatars?names=${names.map(encodeURIComponent).join(',')}`,
      { read: (json) => json as Record<string, string> },
    );
    const byName = new Map(Object.entries(found).map(([name, v]) => [name.toLowerCase(), v]));
    request.until = Date.now() + 60_000;
    setVersions((now) => {
      const next = new Map(now);
      for (const key of names) {
        if (latest.get(key) !== request) continue;
        const version = byName.get(key);
        if (version) next.set(key, version);
        else next.delete(key);
      }
      return next;
    });
  } catch {
    // The change itself succeeded. Keep showing the last version until we can ask again.
    request.until = Date.now() + 10_000;
    setTimeout(checkPictures, 10_000);
  }
}
