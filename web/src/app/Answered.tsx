import { useLocation } from '@solidjs/router';
import { createMemo, Match, Show, Switch } from 'solid-js';
import type { JSX } from '@solidjs/web';
import type { ApiError } from '../api/client';
import { askAgain, type PageState } from '../api/page';
import { Icon } from '../design/Icon';
import { Page } from './Page';
import { Problem } from './Problem';
import { useSession } from './session';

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
        <strong>The server is not responding.</strong> This is what it said before.{' '}
        <button class="as-link" type="button" onClick={askAgain}>
          Try again
        </button>
      </p>
    </div>
  );
}

function NoAnswer(props: { error: ApiError }) {
  return (
    <Switch
      fallback={
        <Page title="This page can't be shown">
          <div class="notice fail on-clot" role="alert">
            <Icon name="issue" />
            <Problem error={props.error} />
          </div>
          <p>
            <button class="button" type="button" onClick={() => window.location.reload()}>
              Try again
            </button>
          </p>
        </Page>
      }
    >
      <Match when={props.error.status === 404}>
        <NothingHere />
      </Match>
      <Match when={props.error.status === 401}>
        <Page title="Sign in to see this page">
          <p class="lead prose">This page is for people who are signed in.</p>
          <p>
            <SignInLink />
          </p>
        </Page>
      </Match>
      <Match when={props.error.status === 403}>
        <Page title="You may not see this page">
          <p class="lead prose">{props.error.message}</p>
        </Page>
      </Match>
    </Switch>
  );
}

/**
 * Nothing exists here, or it is hidden. The server says the same for both, and so does this page:
 * otherwise anybody could find out the names of private repositories.
 */
export function NothingHere() {
  const location = useLocation();
  const { session } = useSession();
  return (
    <Page title="Nothing here">
      <p class="lead prose">
        There is nothing at <code class="address">{location.pathname}</code>, or you may not see it.
      </p>
      <Show when={session().state === 'nobody'}>
        <p>
          <SignInLink /> if it could be private.
        </p>
      </Show>
    </Page>
  );
}

function SignInLink() {
  const location = useLocation();
  const back = () => encodeURIComponent(location.pathname + location.search);
  return <a href={`/user/login?redirect_to=${back()}`}>Sign in</a>;
}
