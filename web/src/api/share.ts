type Json = Record<string, unknown>;

/**
 * The new answer, made of the parts of the old one that did not change. What stays the same object
 * is not drawn again: rows keep their focus, and a selection its place. Things in lists are the
 * same when their id or name is.
 */
export function share<T>(old: unknown, next: T): T {
  if (Object.is(old, next)) return next;
  if (Array.isArray(old) && Array.isArray(next)) return shareList(old, next) as T;
  if (!isObject(old) || !isObject(next)) return next;
  const keys = Object.keys(next);
  let same = keys.length === Object.keys(old).length;
  const mixed: Json = {};
  for (const key of keys) {
    mixed[key] = share(old[key], next[key]);
    if (!(key in old) || !Object.is(mixed[key], old[key])) same = false;
  }
  return (same ? old : mixed) as T;
}

function shareList(old: unknown[], next: unknown[]): unknown[] {
  const before = new Map(old.map((item, at) => [keyOf(item, at), item]));
  const mixed = next.map((item, at) => share(before.get(keyOf(item, at)), item));
  const same = old.length === next.length && mixed.every((item, at) => Object.is(item, old[at]));
  return same ? old : mixed;
}

function keyOf(item: unknown, at: number): unknown {
  if (!isObject(item)) return at;
  return item.id ?? item.name ?? at;
}

function isObject(value: unknown): value is Json {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
