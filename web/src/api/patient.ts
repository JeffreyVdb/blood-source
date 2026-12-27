import { createEffect } from 'solid-js';
import { entryWith } from './page';

/**
 * For a page that can lack something because finding it took too long. It asks for the page once more,
 * with patience, and the answer takes the place of the first one. Says whether that is over, so that
 * what is still missing will not come.
 */
export function usePatience<T extends object>(page: () => T, lacks: (page: T) => boolean) {
  createEffect(
    () => (lacks(page()) ? page() : undefined),
    (page) => {
      if (page) void entryWith(page)?.askPatiently();
    },
  );
  return () => entryWith(page())?.state().final === true;
}
