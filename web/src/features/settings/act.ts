import { createSignal, flush } from 'solid-js';
import { ApiError, inWords } from '../../api/client';
import { toast } from '../../design/toast';

/** Something that a button does at once, one at a time, and what went wrong with it. */
export function createAct() {
  const [doing, setDoing] = createSignal<string>();
  const [error, setError] = createSignal<string>();

  /** `key` says which button turns. `done` is said when it worked. */
  const run = async (key: string, act: () => Promise<unknown>, done?: string) => {
    if (doing() !== undefined) return;
    const back = keepPlace();
    setError(undefined);
    setDoing(key);
    try {
      await act();
      if (done) toast(done);
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      setError(inWords(error));
    } finally {
      setDoing(undefined);
      flush();
      back();
    }
  };
  return { run, error, busy: (key: string) => doing() === key };
}

/**
 * Remembers in which part of the page the focus is. If what had it is gone afterwards, such as
 * the row of something deleted, the focus goes to the heading of that part, not to the top.
 */
export function keepPlace(): () => void {
  const part = document.activeElement?.closest('section');
  return () => {
    const now = document.activeElement;
    if (now && now !== document.body) return;
    const heading = part?.isConnected ? part.querySelector<HTMLElement>('h2') : null;
    (heading ?? document.querySelector<HTMLElement>('main h1'))?.focus({ preventScroll: true });
  };
}
