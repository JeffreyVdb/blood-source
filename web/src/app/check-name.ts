import { createSignal, onCleanup } from 'solid-js';
import { getJson, type Values } from '../api/client';
import { BASE } from '../api/page';
import { wordsFor } from '../api/words';

const TYPING_MS = 200;

interface Verdict {
  name: string;
  /** Why it cannot be had, in words. */
  problem: string | null;
}

/**
 * Whether a name can be had, while somebody types it. `verdict` is undefined until the server has
 * said it about the name as it is now; without an answer the form works all the same.
 */
export function createNameCheck(kind: 'account' | 'repository') {
  const [verdict, setVerdict] = createSignal<Verdict>();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let left: AbortController | undefined;
  const stop = () => {
    clearTimeout(timer);
    left?.abort();
  };
  onCleanup(stop);

  /** `more` is the owner of a repository, or the account that wants another name. */
  const check = (name: string, more: Record<string, string> = {}) => {
    stop();
    setVerdict(undefined);
    if (!name) return;
    const signal = (left = new AbortController()).signal;
    timer = setTimeout(() => {
      getJson(`${BASE}/check-name/${kind}?${new URLSearchParams({ name, ...more })}`, {
        read: (json) => json as Verdict & { code?: string; values?: Values },
        signal,
      })
        .then(async ({ name, problem, code, values }) => {
          const words = problem && (await wordsFor(code, values ?? {}, problem));
          if (!signal.aborted) setVerdict({ name, problem: words });
        })
        .catch(() => undefined);
    }, TYPING_MS);
  };
  return { verdict, check };
}
