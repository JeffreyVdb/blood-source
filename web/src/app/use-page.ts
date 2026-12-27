import { useLocation, useNavigate } from '@solidjs/router';
import { createEffect, createMemo } from 'solid-js';
import { fetchPage, openPage, pageAddress, SLOW_MS, type PageState } from '../api/page';

/**
 * What the server says about the page at the address of the browser. Reading it waits for the
 * first answer, so the page before stays on the screen. If that takes longer than a second it
 * gives a state without `data` and `error`, and the page shows its shape. `<Answered>` does that.
 */
export function usePage<T>(): () => PageState<T> {
  const location = useLocation();
  const navigate = useNavigate();
  const entry = createMemo(() => openPage(pageAddress(location.pathname, location.search)));
  const page = createMemo(() => {
    const now = entry().state();
    if (now.data || now.error || now.slow) return now;
    return answerOf(entry());
  });

  // What is on the screen is asked for again when it changes, and is never dropped.
  createEffect(entry, (shown) => {
    shown.shown += 1;
    return () => void (shown.shown -= 1);
  });
  // An old name leads here. The address becomes the one it has now.
  createEffect(
    () => page().moved,
    (moved) => {
      if (moved) navigate(moved + location.hash, { replace: true, scroll: false });
    },
  );
  return page as () => PageState<T>;
}

/** The first thing there is to show: an answer, or that there is none after a while. */
function answerOf(entry: ReturnType<typeof openPage>): Promise<PageState> {
  return new Promise((resolve) => {
    const late = setTimeout(() => {
      entry.hurry();
      resolve(entry.peek());
    }, SLOW_MS);
    void entry.ask().then(() => {
      clearTimeout(late);
      resolve(entry.peek());
    });
  });
}

/** For the routes: a link that somebody may follow gets the data of its page beforehand. */
export function fetchForRoute({ location }: { location: { pathname: string; search: string } }) {
  void fetchPage(pageAddress(location.pathname, location.search));
}
