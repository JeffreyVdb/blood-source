import { createSignal, flush } from 'solid-js';
import * as fields from '#texts/fields';
import { ApiError, inWords } from '../../api/client';
import { toast } from '../../design/toast';

/** Something that a button does at once, one at a time, and what went wrong with it. */
export function createAct() {
  const [doing, setDoing] = createSignal<string>();
  const [error, setError] = createSignal<string>();

  const pending = () => doing() !== undefined;

  /** `key` says which button turns. `done` is said when it worked. */
  const attempt = async (key: string, act: () => Promise<unknown>, done?: string) => {
    if (pending()) {
      setError(fields.changePending);
      return false;
    }
    const back = keepPlace();
    setError(undefined);
    setDoing(key);
    try {
      await act();
      if (done) toast(done);
      return true;
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      setError(inWords(error));
      return false;
    } finally {
      if (error() === fields.changePending) setError(undefined);
      setDoing(undefined);
      flush();
      back();
    }
  };
  const run = async (...args: Parameters<typeof attempt>) => {
    await attempt(...args);
  };
  return { run, attempt, pending, error, busy: (key: string) => doing() === key };
}

/**
 * Remembers in which part of the page the focus is. If what had it is gone afterwards, such as
 * the row of something deleted, the focus goes to the heading of that part, not to the top.
 */
export function keepPlace(): () => void {
  const before = document.activeElement;
  const part = before?.closest('section');
  return () => {
    const now = document.activeElement;
    if (now && now !== document.body) return;
    if (before instanceof HTMLElement && before.isConnected && before !== document.body) {
      before.focus({ preventScroll: true });
      if (document.activeElement === before) return;
    }
    const heading = part?.isConnected ? part.querySelector<HTMLElement>('h2') : null;
    (heading ?? document.querySelector<HTMLElement>('main h1'))?.focus({ preventScroll: true });
  };
}

/** Keep the values of an open panel until the server has taken them. */
export async function finishPanel(
  form: HTMLFormElement,
  close: () => void,
  sent: Promise<boolean>,
) {
  if (await sent) {
    form.reset();
    close();
  } else if (form.closest(':popover-open')) {
    form.querySelector('input')?.focus();
  }
}
