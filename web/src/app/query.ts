/** The address of the same page with other words in its query. `undefined` and '' take one away. */
export function withQuery(
  location: { pathname: string; search: string },
  changes: Record<string, string | undefined>,
): string {
  const query = new URLSearchParams(location.search);
  for (const [name, value] of Object.entries(changes)) {
    if (value) query.set(name, value);
    else query.delete(name);
  }
  const text = query.toString();
  return location.pathname + (text && `?${text}`);
}
