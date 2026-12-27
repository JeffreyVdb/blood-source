import { createEffect } from 'solid-js';
import * as t from '#texts/later';
import { inWords } from './client';
import { entryWith } from './page';

/** Something that comes after its page. */
export interface Later {
  /** Why it did not come, in words. Empty while it can still come. */
  wrong: () => string;
  again: () => void;
}

/**
 * For a page that can lack something because finding it took too long. It asks for the page once more,
 * with patience, and the answer takes the place of the first one. `<Awaited>` shows what became of it.
 */
export function usePatience<T extends object>(page: () => T, lacks: (page: T) => boolean): Later {
  const state = () => entryWith(page())?.state();
  createEffect(
    () => {
      const now = state();
      return now && !now.final && !now.late && lacks(page()) ? page() : undefined;
    },
    (page) => {
      if (page) void entryWith(page)?.askPatiently();
    },
  );
  return {
    wrong: () => {
      const now = state();
      if (now?.late) return inWords(now.late);
      return now?.final ? t.tookTooLong : '';
    },
    again: () => void entryWith(page())?.askPatiently(true),
  };
}
