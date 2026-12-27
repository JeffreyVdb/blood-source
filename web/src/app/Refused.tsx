import { useLocation } from '@solidjs/router';
import * as common from '#texts/common';
import * as t from '#texts/no-answer';
import { Match, Show, Switch } from 'solid-js';
import type { ApiError } from '../api/client';
import { Page } from './Page';
import { useSession } from './session';

/** The server answered that there is no page for whoever asks: 401, 403 or 404. */
export default function Refused(props: { error: ApiError }) {
  return (
    <Switch fallback={<NothingHere />}>
      <Match when={props.error.status === 401}>
        <Page title={t.signInToSee}>
          <p class="lead prose">{t.forSignedIn}</p>
          <p>
            <SignInLink words={common.signIn} />
          </p>
        </Page>
      </Match>
      <Match when={props.error.status === 403}>
        <Page title={t.mayNotSee}>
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
    <Page title={t.nothingHere}>
      <p class="lead prose">
        {t.nothingAt({ address: () => <code class="address">{location.pathname}</code> })}
      </p>
      <Show when={session().state === 'nobody'}>
        <p>{t.signInIfPrivate({ link: (words) => <SignInLink words={words} /> })}</p>
      </Show>
    </Page>
  );
}

export function SignInLink(props: { words: string }) {
  const location = useLocation();
  const back = () => encodeURIComponent(location.pathname + location.search);
  return <a href={`/user/login?redirect_to=${back()}`}>{props.words}</a>;
}
