import { createContext, createSignal, onSettled, useContext, type ParentProps } from 'solid-js';
import { getSession, type Person } from '../api/session';

/** Who is signed in. `unknown` means that the server did not say. */
export type SessionState =
  | { state: 'asking' | 'nobody' | 'unknown'; person?: undefined }
  | { state: 'person'; person: Person };

const SessionContext = createContext<{ session: () => SessionState }>();

/** Asks once who is signed in, for the bar and every page. Signing in and out load a page anew. */
export function SessionProvider(props: ParentProps) {
  const [session, setSession] = createSignal<SessionState>({ state: 'asking' });

  onSettled(() => {
    const left = new AbortController();
    getSession(left.signal).then(
      (person) => setSession(person ? { state: 'person', person } : { state: 'nobody' }),
      () => left.signal.aborted || setSession({ state: 'unknown' }),
    );
    return () => left.abort();
  });

  return <SessionContext value={{ session }}>{props.children}</SessionContext>;
}

export const useSession = () => useContext(SessionContext);
