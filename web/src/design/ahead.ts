/**
 * Fetches code before somebody needs it. Without a connection that fails, which is no problem yet: whoever
 * needs it fetches it again.
 */
export function ahead(load: () => unknown): void {
  Promise.resolve(load()).catch(() => {});
}
