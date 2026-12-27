import { useLocation } from '@solidjs/router';
import { createSignal, Match, Show, Switch } from 'solid-js';
import { signOut, type Person } from '../api/session';
import { Avatar } from '../design/Avatar';
import { Icon } from '../design/Icon';
import { Menu } from '../design/Menu';
import { useActions } from './actions';
import { accountAddress } from './addresses';
import { leaveTo } from './leave';
import { useSession } from './session';

/** The end of the bar: who is signed in and signing out, or the way to sign in. */
export function AccountMenu(props: { onHelp: () => void }) {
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
      <Match when={session().person}>
        {(person) => <OwnMenu person={person()} onHelp={() => props.onHelp()} />}
      </Match>
      <Match when={session().state === 'nobody' && !signsIn()}>
        <a class="bar-link" href={`/user/login${back()}`}>
          Sign in
        </a>
      </Match>
    </Switch>
  );
}

function OwnMenu(props: { person: Person; onHelp: () => void }) {
  useActions(() => [
    { words: 'Your page', group: 'Go to', icon: 'person', to: accountAddress(props.person.name) },
    { words: 'Your settings', group: 'Go to', icon: 'gear', to: '/user/settings' },
    ...(props.person.is_admin
      ? ([{ words: 'Administration', group: 'Go to', icon: 'lock', to: '/admin' }] as const)
      : []),
  ]);
  return (
    <Menu
      class="bar-link account-button"
      label={`Account: ${props.person.name}`}
      align="end"
      button={
        <>
          <Avatar account={props.person.name} name={props.person.full_name} />
          <span class="account-name">{props.person.name}</span>
        </>
      }
    >
      {(close) => (
        <>
          <p class="menu-note">
            Signed in as <strong class="address">{props.person.name}</strong>
          </p>
          <a href={accountAddress(props.person.name)}>
            <Icon name="person" />
            Your page
          </a>
          <a href="/user/settings">
            <Icon name="gear" />
            Settings
          </a>
          <Show when={props.person.is_admin}>
            <a href="/admin">
              <Icon name="lock" />
              Administration
            </a>
          </Show>
          <button
            type="button"
            onClick={() => {
              close();
              props.onHelp();
            }}
          >
            <Icon name="keyboard" />
            Keyboard shortcuts
          </button>
          <div class="menu-end">
            <SignOutButton />
          </div>
        </>
      )}
    </Menu>
  );
}

/** What somebody who is signed in can make. */
export function CreateMenu() {
  const { session } = useSession();
  return (
    <Show when={session().person}>
      <CreateList />
    </Show>
  );
}

function CreateList() {
  useActions(() => [
    { words: 'New repository', group: 'Create', icon: 'plus', to: '/repo/create' },
    { words: 'New organisation', group: 'Create', icon: 'plus', to: '/org/create' },
  ]);
  return (
    <Menu
      class="bar-link"
      label="Create"
      title="Create"
      align="end"
      button={
        <>
          <Icon name="plus" />
          <span class="bar-words">New</span>
        </>
      }
    >
      <a href="/repo/create">
        <Icon name="repo" />
        New repository
      </a>
      <a href="/org/create">
        <Icon name="people" />
        New organisation
      </a>
    </Menu>
  );
}

export function SignOutButton(props: { then?: string }) {
  const [state, setState] = createSignal<'idle' | 'busy' | 'failed'>('idle');
  const leave = async () => {
    if (state() === 'busy') return;
    setState('busy');
    try {
      await signOut();
      await leaveTo(props.then ?? '/');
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
