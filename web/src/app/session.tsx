import { createContext, createSignal, onSettled, useContext, type ParentProps } from 'solid-js';
import { watchAccount } from '../api/client';
import { doubtShown } from '../api/page';
import { getSession, type Person } from '../api/session';
import { loadAnew } from './leave';

/** Who is signed in. `unknown` means that the server did not say. */
export type SessionState =
  | { state: 'asking' | 'nobody' | 'unknown'; person?: undefined }
  | { state: 'person'; person: Person };

const SessionContext = createContext<{ session: () => SessionState }>();

// Not what is only there to be copied, such as the address for Git.
const TEXTS = ':is(input:not([type=checkbox], [type=radio]), textarea):not([readonly], [hidden])';
/** Whether something was typed here that a new load would throw away. */
const hasTyped = () =>
  [...document.querySelectorAll<HTMLInputElement>(TEXTS)].some(
    (field) => field.value !== field.defaultValue,
  );

/**
 * Says who is signed in, for the bar and every page. It asks at the start, and again when somebody
 * comes back to this tab. Signing in and out load a page anew. If another tab did that, this one
 * loads anew as soon as it hears of it, so that nothing of the person before is left. Where
 * something was typed, the page stays and says so, and the server refuses what it sends.
 */
export function SessionProvider(props: ParentProps) {
  const [session, setSession] = createSignal<SessionState>(
    { state: 'asking' },
    { equals: (a, b) => JSON.stringify(a) === JSON.stringify(b) },
  );

  onSettled(() => {
    const left = new AbortController();
    const { signal } = left;
    watchAccount((error) => (hasTyped() ? doubtShown(error) : loadAnew()));
    let isAsking = false;
    const ask = async () => {
      if (isAsking) return;
      isAsking = true;
      try {
        const person = await getSession(signal);
        setSession(person ? { state: 'person', person } : { state: 'nobody' });
      } catch {
        // What it said before is more than nothing.
        if (!signal.aborted) setSession((now) => (now.person ? now : { state: 'unknown' }));
      }
      isAsking = false;
    };
    const comeBack = () => {
      if (document.visibilityState === 'visible') void ask();
    };
    void ask();
    window.addEventListener('focus', comeBack, { signal });
    document.addEventListener('visibilitychange', comeBack, { signal });
    return () => left.abort();
  });

  return <SessionContext value={{ session }}>{props.children}</SessionContext>;
}

export const useSession = () => useContext(SessionContext);
