import { useLocation } from '@solidjs/router';
import { createEffect, Errored, Loading, type ParentProps } from 'solid-js';
import mark from '../../../ui/brand/mark-on-scarlet.svg?no-inline';
import { AccountMenu } from './AccountMenu';
import { PageError } from './PageError';
import { SessionProvider } from './session';

/** What stays when the page changes: the skip link, the bar and the main region. */
export function Frame(props: ParentProps) {
  let main: HTMLElement | undefined;
  const location = useLocation();

  // A browser moves to the top of a new page and reads it out. After a change of page
  // without a load we do that ourselves, at the heading of the page that has arrived.
  createEffect(
    () => location.pathname,
    () => (main?.querySelector<HTMLElement>('h1') ?? main)?.focus({ preventScroll: true }),
    { defer: true },
  );

  return (
    <SessionProvider>
      <a
        class="skip button on-scarlet"
        href="#main"
        onClick={(event) => {
          event.preventDefault();
          main?.focus();
        }}
      >
        Skip to content
      </a>
      <header class="bar on-scarlet">
        <a class="wordmark" href="/">
          <img src={mark} alt="" width="34" height="34" />
          Blood Source
        </a>
        <AccountMenu />
      </header>
      <main id="main" class="page" tabindex="-1" ref={(element) => (main = element)}>
        <Errored fallback={(error, retry) => <PageError error={error()} retry={retry} />}>
          <Loading fallback={<p class="muted">Loading the page…</p>}>{props.children}</Loading>
        </Errored>
      </main>
    </SessionProvider>
  );
}
