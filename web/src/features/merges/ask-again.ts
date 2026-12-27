import { createEffect } from 'solid-js';
import { forget } from '../../api/page';

const SLOWEST_MS = 15_000;

/**
 * Asks for a page again while the server is at work on it, at first after `wait()` and then less and
 * less often. Nobody looks at a page in the background, so it waits there.
 */
export function useAskingAgain(address: () => string, wait: () => number | undefined) {
  createEffect(
    () => ({ address: address(), wait: wait() }),
    ({ address, wait }) => {
      if (wait === undefined) return;
      let next = wait;
      let timer: ReturnType<typeof setTimeout>;
      const later = () => {
        timer = setTimeout(async () => {
          if (!document.hidden) await forget(address);
          next = Math.min(SLOWEST_MS, next * 1.3);
          if (!isOver) later();
        }, next);
      };
      let isOver = false;
      later();
      return () => {
        isOver = true;
        clearTimeout(timer);
      };
    },
  );
}
