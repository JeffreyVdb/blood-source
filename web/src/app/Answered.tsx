import { createMemo, lazy, Show } from 'solid-js';
import type { JSX } from '@solidjs/web';
import * as t from '#texts/common';
import type { ApiError } from '../api/client';
import { askAgain, type PageState } from '../api/page';
import { Icon } from '../design/Icon';
import { Page } from './Page';
import { Problem } from './Problem';

/** Few people need them, and the server is there to send them: it has just answered. */
const Refused = lazy(() => import('./Refused'));

/**
 * A page made of an answer: the page when it is there, its shape while it takes long, and in
 * words why there is none. `waiting` is one of the shapes of src/design/Shape.tsx.
 */
export function Answered<T>(props: {
  page: PageState<T>;
  waiting: JSX.Element;
  children: (data: () => NonNullable<T>) => JSX.Element;
}) {
  // The page reads this until it is gone. When the answer becomes an error, some of it is still read
  // once more, because <Show> is compiled to a plain condition. Then the last answer stands in.
  const kept = createMemo<T | undefined>((before) => props.page.data ?? before);
  return (
    <Show
      when={props.page.data}
      fallback={
        <Show when={props.page.error} fallback={props.waiting}>
          {(error) => <NoAnswer error={error()} />}
        </Show>
      }
    >
      <>
        <Show when={props.page.error}>
          <Old />
        </Show>
        {props.children(kept as () => NonNullable<T>)}
      </>
    </Show>
  );
}

/** The page is there, but the server is not: what it said before may no longer be true. */
function Old() {
  return (
    <div class="notice wait" role="status">
      <Icon name="wait" />
      <p>
        <strong>{t.noResponse}</strong> {t.saidBefore}{' '}
        <button class="as-link" type="button" onClick={askAgain}>
          {t.tryAgain}
        </button>
      </p>
    </div>
  );
}

function NoAnswer(props: { error: ApiError }) {
  return (
    <Show
      when={[401, 403, 404].includes(props.error.status)}
      fallback={
        <Page title={t.cannotBeShown}>
          <div class="notice fail on-clot" role="alert">
            <Icon name="issue" />
            <Problem error={props.error} />
          </div>
          <p>
            <button class="button" type="button" onClick={() => window.location.reload()}>
              {t.tryAgain}
            </button>
          </p>
        </Page>
      }
    >
      <Refused error={props.error} />
    </Show>
  );
}
