/**
 * Loads an address like a link that somebody opens. After signing in or out, a real load makes
 * sure that nothing of the person before is left, and password managers notice that it worked.
 * It is never done: a form that waits for it stays busy until the page is gone.
 */
export function leaveTo(address: string): Promise<never> {
  window.location.assign(address);
  return new Promise(() => {});
}

/** Loads this page anew, when it is about another account than the one that is signed in now. */
export const loadAnew = () => window.location.reload();
