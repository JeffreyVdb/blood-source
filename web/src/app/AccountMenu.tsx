import { useLocation } from '@solidjs/router';
import { createSignal, Match, Show, Switch } from 'solid-js';
import * as t from '#texts/common';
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
  // These pages are about signing in already.
  const signsIn = () => ['/user/login', '/invite', '/setup'].includes(location.pathname);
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
          {t.signIn}
        </a>
      </Match>
    </Switch>
  );
}

function OwnMenu(props: { person: Person; onHelp: () => void }) {
  useActions(() => [
    { words: t.yourPage, group: t.goTo, icon: 'person', to: accountAddress(props.person.name) },
    { words: t.waitingForYou, group: t.goTo, icon: 'history', to: '/user/waiting' },
    { words: t.yourIssues, group: t.goTo, icon: 'issue', to: '/issues' },
    { words: t.yourMerges, group: t.goTo, icon: 'pull', to: '/pulls' },
    { words: t.yourSettings, group: t.goTo, icon: 'gear', to: '/user/settings' },
    ...(props.person.is_admin
      ? ([{ words: t.administration, group: t.goTo, icon: 'lock', to: '/admin' }] as const)
      : []),
  ]);
  return (
    <Menu
      class="bar-link account-button"
      label={t.account({ name: props.person.name })}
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
            {t.signedInAs({ name: () => <strong class="address">{props.person.name}</strong> })}
          </p>
          <a href={accountAddress(props.person.name)}>
            <Icon name="person" />
            {t.yourPage}
          </a>
          <a href="/user/waiting">
            <Icon name="history" />
            {t.waitingForYou}
          </a>
          <a href="/issues">
            <Icon name="issue" />
            {t.yourIssues}
          </a>
          <a href="/pulls">
            <Icon name="pull" />
            {t.yourMerges}
          </a>
          <a href="/user/settings">
            <Icon name="gear" />
            {t.settings}
          </a>
          <Show when={props.person.is_admin}>
            <a href="/admin">
              <Icon name="lock" />
              {t.administration}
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
            {t.keyboardShortcuts}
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
    { words: t.newRepository, group: t.create, icon: 'plus', to: '/repo/create' },
    { words: t.newOrganisation, group: t.create, icon: 'plus', to: '/org/create' },
  ]);
  return (
    <Menu
      class="bar-link"
      label={t.newOne}
      title={t.newOne}
      align="end"
      button={
        <>
          <Icon name="plus" />
          <span class="bar-words">{t.newOne}</span>
        </>
      }
    >
      <a href="/repo/create">
        <Icon name="repo" />
        {t.newRepository}
      </a>
      <a href="/org/create">
        <Icon name="people" />
        {t.newOrganisation}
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
        {t.signOut}
      </button>
      <div role="alert">
        <Show when={state() === 'failed'}>
          <p class="error">
            <Icon name="issue" />
            {t.stillSignedIn}
          </p>
        </Show>
      </div>
    </>
  );
}
