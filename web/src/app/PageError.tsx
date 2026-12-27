import { createEffect } from 'solid-js';
import { Page } from './Page';

/**
 * Stands in for a page that broke. The usual reason is an update of the server: the files
 * that an open page still asks for are gone then, and loading it again gets the new ones.
 */
export function PageError(props: { error: unknown; retry: () => void }) {
  createEffect(
    () => props.error,
    (error) => console.error(error),
  );

  return (
    <Page title="This page did not load">
      <p class="lead prose">
        Something went wrong in the web interface. If the server was just updated, loading the page
        again fixes it.
      </p>
      <p class="choices">
        <button class="button" type="button" onClick={() => window.location.reload()}>
          Load again
        </button>
        <a href="/" onClick={() => props.retry()}>
          Go to the start page
        </a>
      </p>
    </Page>
  );
}
