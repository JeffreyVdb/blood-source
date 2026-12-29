/** Far enough that things are there before somebody who scrolls fast sees them. */
const NEAR = '1500px 0px';

const known = new WeakMap<Element, (near: boolean) => void>();
let observer: IntersectionObserver | undefined;

/** Says when an element comes near the screen and when it leaves. Returns how to stop. */
export function watchNear(element: Element, say: (near: boolean) => void): () => void {
  if (typeof IntersectionObserver === 'undefined') {
    say(true);
    return () => {};
  }
  observer ??= new IntersectionObserver(
    (seen) => {
      for (const { isIntersecting, target } of seen) known.get(target)?.(isIntersecting);
    },
    { rootMargin: NEAR },
  );
  known.set(element, say);
  observer.observe(element);
  return () => {
    known.delete(element);
    observer?.unobserve(element);
  };
}

/** Calls `then` once, when the element comes near the screen. Returns how to stop waiting. */
export function whenNear(element: Element, then: () => void): () => void {
  let isDone = false;
  const stop = watchNear(element, (near) => {
    if (!near || isDone) return;
    isDone = true;
    // Later, because without an observer this runs before `stop` is there.
    queueMicrotask(() => stop());
    then();
  });
  return stop;
}

/** Does things one after the other when the browser has nothing else to do. */
const waiting = new Set<() => void>();
export function soon(run: () => void): () => void {
  if (waiting.size === 0) idle(work);
  waiting.add(run);
  return () => void waiting.delete(run);
}
function work(deadline?: IdleDeadline) {
  do {
    const [run] = waiting;
    if (!run) break;
    waiting.delete(run);
    run();
  } while (waiting.size > 0 && deadline && deadline.timeRemaining() > 4);
  if (waiting.size > 0) idle(work);
}
const idle = (run: (deadline?: IdleDeadline) => void) =>
  typeof requestIdleCallback === 'undefined'
    ? setTimeout(() => run(), 16)
    : requestIdleCallback(run, { timeout: 100 });
