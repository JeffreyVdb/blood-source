import { number } from './language';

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

/** '1 repository', '1,234 repositories'. */
export const counted = (count: number, one: string, many: string) =>
  `${number(count)} ${count === 1 ? one : many}`;
