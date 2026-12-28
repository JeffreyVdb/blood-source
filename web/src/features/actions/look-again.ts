import { createEffect, createSignal, onCleanup } from 'solid-js';
import { forget } from '../../api/page';

/**
 * Asks for a page again every `wait()` milliseconds, and as soon as somebody comes back to it. Nothing is
 * asked while nobody can see it, so a tab in the background costs the server nothing.
 */
export function useLookingAgain(address: () => string, wait: () => number | undefined) {
  createEffect(
    () => ({ address: address(), wait: wait() }),
    ({ address, wait }) => {
      if (wait === undefined) return;
      let isOver = false;
      let isAsking = false;
      let timer: ReturnType<typeof setTimeout> | undefined;
      const later = () => {
        clearTimeout(timer);
        if (!isOver && !document.hidden) timer = setTimeout(() => void look(), wait);
      };
      const look = async () => {
        if (isAsking) return;
        isAsking = true;
        await forget(address);
        isAsking = false;
        later();
      };
      const seen = () => (document.hidden ? clearTimeout(timer) : void look());
      document.addEventListener('visibilitychange', seen);
      later();
      return () => {
        isOver = true;
        clearTimeout(timer);
        document.removeEventListener('visibilitychange', seen);
      };
    },
  );
}

/** A clock for how long something has been running: it goes only while `isOn`. */
export function useSeconds(isOn: () => boolean): () => number {
  const [now, setNow] = createSignal(Date.now());
  let timer: ReturnType<typeof setInterval> | undefined;
  createEffect(isOn, (on) => {
    clearInterval(timer);
    if (!on) return;
    timer = setInterval(() => !document.hidden && setNow(Date.now()), 1000);
  });
  onCleanup(() => clearInterval(timer));
  return now;
}
