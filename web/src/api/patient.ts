import { createEffect, createMemo, createSignal } from 'solid-js';
import * as t from '#texts/later';
import { getJson, inWords } from './client';
import { BASE, fetchPage, forget, pageAddress } from './page';

/** What was asked already, by address, and what came of it. Once is enough unless it failed. */
const asked = new Map<string, Promise<unknown>>();
const LONG_MS = 60_000;

/** Something that comes after its page. */
export interface Later {
  /** Why it did not come, in words. Empty while it can still come. */
  wrong: () => string;
  again: () => void;
}

/**
 * For what took too long to be in the page. `missing` is the address that asks the server for it
 * with more patience, or nothing when it is there. The server keeps what it finds, so the page is
 * then asked for once more. `<Awaited>` shows what became of it.
 */
export function useLater(missing: () => string | undefined): Later {
  const [wrong, setWrong] = createSignal('');
  const address = createMemo(missing);
  let turn = 0;

  const ask = (address: string) => {
    const mine = (turn += 1);
    setWrong('');
    const here = pageAddress(window.location.pathname, window.location.search);
    const answer =
      asked.get(address) ??
      getJson(address, { read: () => undefined, timeout: LONG_MS })
        .then(() => forget(here))
        .then(() => fetchPage(here));
    asked.set(address, answer);
    const say = (words: string) => mine === turn && setWrong(words);
    answer.then(
      // The page has it now, and then nobody listens here any more. Or that was too little time too.
      () => setTimeout(say, 0, t.tookTooLong),
      (error) => {
        if (asked.get(address) === answer) asked.delete(address);
        say(inWords(error));
      },
    );
  };

  createEffect(address, (address) => {
    if (address) ask(address);
    else setWrong('');
    return () => void (turn += 1);
  });
  const again = () => {
    const now = address();
    if (!now) return;
    asked.delete(now);
    ask(now);
  };
  return { wrong, again };
}

/** The same for pages that find it out themselves when they are asked with `patient`. */
export const usePatience = (lacks: () => boolean): Later =>
  useLater(() => {
    if (!lacks()) return undefined;
    const here = pageAddress(window.location.pathname, window.location.search);
    return `${BASE}/page${here}${here.includes('?') ? '&' : '?'}patient=1`;
  });
