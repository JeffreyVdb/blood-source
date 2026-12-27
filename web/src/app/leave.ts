/**
 * Loads an address like a link that somebody opens. After signing in or out, a real load makes
 * sure that nothing of the person before is left, and password managers notice that it worked.
 */
export function leaveTo(address: string) {
  window.location.assign(address);
}
