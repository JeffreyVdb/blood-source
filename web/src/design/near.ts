/** Things are ready before they come onto the screen, also when somebody scrolls fast. */
const NEAR = '1500px 0px';

const waiting = new WeakMap<Element, () => void>();
let observer: IntersectionObserver | undefined;

/** Calls `then` once, when the element comes near the screen. Returns how to stop waiting. */
export function whenNear(element: Element, then: () => void): () => void {
  if (typeof IntersectionObserver === 'undefined') {
    then();
    return () => {};
  }
  observer ??= new IntersectionObserver(
    (seen) => {
      for (const { isIntersecting, target } of seen) {
        const then = isIntersecting && waiting.get(target);
        if (!then) continue;
        waiting.delete(target);
        observer?.unobserve(target);
        then();
      }
    },
    { rootMargin: NEAR },
  );
  waiting.set(element, then);
  observer.observe(element);
  return () => {
    if (waiting.get(element) !== then) return;
    waiting.delete(element);
    observer?.unobserve(element);
  };
}
