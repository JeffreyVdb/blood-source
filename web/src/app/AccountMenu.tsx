import { useLocation } from '@solidjs/router';
import { createSignal, Match, Show, Switch } from 'solid-js';
import { signOut } from '../api/session';
import { Icon } from '../design/Icon';
import { leaveTo } from './leave';
import { useSession } from './session';

/** The end of the bar: who is signed in and signing out, or the way to sign in. */
export function AccountMenu() {
  const { session } = useSession();
  const location = useLocation();
  // These two pages are about signing in already.
  const signsIn = () => ['/user/login', '/invite'].includes(location.pathname);
  const back = () => {
    const here = location.pathname + location.search;
    return here === '/' ? '' : `?redirect_to=${encodeURIComponent(here)}`;
  };

  return (
    <Switch>
      <Match when={session().person}>{(person) => <Menu name={person().name} />}</Match>
      <Match when={session().state === 'nobody' && !signsIn()}>
        <a class="bar-link account" href={`/user/login${back()}`}>
          Sign in
        </a>
      </Match>
    </Switch>
  );
}

function Menu(props: { name: string }) {
  return (
    <div class="account">
      <button
        class="bar-link account-button"
        type="button"
        popovertarget="account-menu"
        aria-label={`Account: ${props.name}`}
      >
        <Icon name="person" />
        <span class="account-name">{props.name}</span>
      </button>
      {/* The browser closes it on Escape and on a click elsewhere, and gives the focus back. */}
      <div id="account-menu" class="sheet float account-menu on-serum" popover="auto">
        <p>
          Signed in as <strong class="address">{props.name}</strong>
        </p>
        <SignOutButton />
      </div>
    </div>
  );
}

export function SignOutButton(props: { then?: string }) {
  const [state, setState] = createSignal<'idle' | 'busy' | 'failed'>('idle');
  const leave = async () => {
    if (state() === 'busy') return;
    setState('busy');
    try {
      await signOut();
      leaveTo(props.then ?? '/');
    } catch {
      setState('failed');
    }
  };

  return (
    <>
      <button
        class="button quiet"
        type="button"
        aria-busy={state() === 'busy' ? 'true' : 'false'}
        onClick={leave}
      >
        Sign out
      </button>
      <div role="alert">
        <Show when={state() === 'failed'}>
          <p class="error">
            <Icon name="issue" />
            You are still signed in, because the server did not answer. Try again.
          </p>
        </Show>
      </div>
    </>
  );
}
