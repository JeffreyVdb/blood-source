import { createEffect, createSignal, onSettled, Show } from 'solid-js';
import * as t from '#texts/common';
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
    <Page title={t.didNotLoad}>
      <Show when={unreachable()} fallback={<p class="lead prose">{t.wentWrong}</p>}>
        {(error) => (
          <div class="notice fail on-clot" role="alert">
            <Icon name="issue" />
            <Problem error={error()} />
          </div>
        )}
      </Show>
      <p class="choices">
        <button class="button" type="button" onClick={load}>
          {t.loadAgain}
        </button>
        <a href="/" onClick={() => props.retry()}>
          {t.goToStart}
        </a>
      </p>
    </Page>
  );
}
