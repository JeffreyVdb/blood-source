import { createEffect } from 'solid-js';

/**
 * Which row comes after one that is gone: the next one that is still there, or the last one. Undefined if none is
 * left.
 */
export function rowAfter<Id>(
  gone: Id,
  before: readonly Id[],
  after: readonly Id[],
): Id | undefined {
  const left = new Set(after);
  const next = before.slice(before.indexOf(gone) + 1).find((id) => left.has(id));
  return next ?? after.at(-1);
}

/**
 * A list that is asked for again can lose the row that somebody is at, and with it their place on the page. Then
 * the next row gets the focus, or the filters when there is none. The rows are the children of `list`, in the
 * order of `ids`.
 */
export function useKeptFocus<Id>(
  ids: () => readonly Id[],
  list: () => HTMLElement | undefined,
  filters: () => HTMLElement | undefined,
): void {
  createEffect(
    () => {
      const now = ids();
      // The rows on the screen are still those from before.
      const rows = [...(list()?.children ?? [])];
      return { now, at: rows.findIndex((row) => row.contains(document.activeElement)) };
    },
    ({ now, at }, last) => {
      const before = last?.now ?? [];
      const gone = before[at];
      if (gone === undefined || now.includes(gone)) return;
      const next = rowAfter(gone, before, now);
      const place = next === undefined ? filters() : list()?.children[now.indexOf(next)];
      place?.querySelector<HTMLElement>('a, button')?.focus();
    },
  );
}
