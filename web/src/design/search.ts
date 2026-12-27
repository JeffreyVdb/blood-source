import { createEffect, createSignal } from 'solid-js';
import { inWords } from '../api/client';

/** Between two letters of somebody who types, so that not each of them is a question. */
const TYPING_MS = 70;

/** What the server finds for some words, for a `<Picker>`. An old answer never replaces a newer one. */
export function createSearch<T>(
  words: () => string,
  ask: (words: string, signal: AbortSignal) => Promise<T>,
) {
  const [answer, setAnswer] = createSignal<{ words?: string; found?: T; wrong?: string }>({});
  const [turn, setTurn] = createSignal(0);
  let isFirst = true;

  createEffect(
    () => ({ words: words(), turn: turn() }),
    ({ words }) => {
      const left = new AbortController();
      const { signal } = left;
      const run = async () => {
        try {
          const found = await ask(words, signal);
          if (!signal.aborted) setAnswer({ words, found });
        } catch (error) {
          if (!signal.aborted) setAnswer({ words, wrong: inWords(error) });
        }
      };
      const timer = setTimeout(run, isFirst ? 0 : TYPING_MS);
      isFirst = false;
      return () => {
        clearTimeout(timer);
        left.abort();
      };
    },
  );
  return {
    /** For the words that were asked last. Nothing at first, and when it failed. */
    found: () => answer().found,
    /** It is not about these words yet. */
    busy: () => answer().words !== words(),
    wrong: () => (answer().words === words() ? answer().wrong : undefined),
    again: () => {
      setAnswer({});
      setTurn((now) => now + 1);
    },
  };
}
