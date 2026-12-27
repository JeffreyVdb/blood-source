import { createEffect } from 'solid-js';
import { getJson } from './client';
import { BASE, fetchPage, forget, pageAddress } from './page';

/** What was asked for already. Once is enough, whatever the answer. */
const asked = new Set<string>();
const LONG_MS = 60_000;

/**
 * For a page that says that something took too long. It asks for the same with more patience,
 * which makes the server keep the answer, and then for the page once more.
 */
export function usePatience(lacks: () => boolean) {
  createEffect(lacks, (lacks) => {
    if (!lacks) return;
    const here = pageAddress(window.location.pathname, window.location.search);
    if (asked.has(here)) return;
    asked.add(here);
    const patient = `${BASE}/page${here}${here.includes('?') ? '&' : '?'}patient=1`;
    void getJson(patient, { read: () => undefined, timeout: LONG_MS }).then(
      () => forget(here).then(() => fetchPage(here)),
      // The page says what it knows. Another visit asks again.
      () => asked.delete(here),
    );
  });
}
