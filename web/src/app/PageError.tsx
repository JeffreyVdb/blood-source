import { createEffect, createSignal, onSettled, Show } from 'solid-js';
import { ApiError } from '../api/client';
import { getStatus } from '../api/status';
import { Icon } from '../design/Icon';
import { Page } from './Page';
import { Problem } from './Problem';

/**
 * Stands in for a page that broke. The usual reasons are that its code could not be fetched,
 * because the server is gone, or was updated: the files that an open page still asks for do not
 * exist then, and loading it again gets the new ones.
 */
export function PageError(props: { error: unknown; retry: () => void }) {
  const [unreachable, setUnreachable] = createSignal<ApiError>();
  const load = () => window.location.reload();
  createEffect(
    () => props.error,
    (error) => console.error(error),
  );
  onSettled(() => {
    getStatus().catch((error) => {
      if (error instanceof ApiError && error.kind === 'unreachable') setUnreachable(error);
    });
    window.addEventListener('online', load);
    return () => window.removeEventListener('online', load);
  });

  return (
    <Page title="This page did not load">
      <Show
        when={unreachable()}
        fallback={
          <p class="lead prose">
            Something went wrong in the web interface. If the server was just updated, loading the
            page again fixes it.
          </p>
        }
      >
        {(error) => (
          <div class="notice fail on-clot" role="alert">
            <Icon name="issue" />
            <Problem error={error()} />
          </div>
        )}
      </Show>
      <p class="choices">
        <button class="button" type="button" onClick={load}>
          Load again
        </button>
        <a href="/" onClick={() => props.retry()}>
          Go to the start page
        </a>
      </p>
    </Page>
  );
}
