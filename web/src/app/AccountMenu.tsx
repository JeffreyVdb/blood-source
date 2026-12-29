import { useLocation } from '@solidjs/router';
import { lazy, Match, Show, Switch } from 'solid-js';
import * as t from '#texts/common';
import type { Person } from '../api/session';
import { Avatar } from '../design/Avatar';
import { Icon } from '../design/Icon';
import { Menu } from '../design/Menu';
import { useActions } from './actions';
import { Extra } from './Extra';
import { useSession } from './session';

// They come right after the page, so that nobody waits for them before it.
const OwnItems = lazy(() => import('./OwnItems'));
const Unread = lazy(() => import('../features/notifications/Unread'));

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
  return (
    <>
      <a class="bar-link bell" href="/notifications" title={t.notifications}>
        <Icon name="bell" />
        <span class="sr">{t.notifications}</span>
        <Extra>
          <Unread />
        </Extra>
      </a>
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
          <Extra
            failed={
              <button type="button" onClick={() => window.location.reload()}>
                {t.loadAgain}
              </button>
            }
          >
            <OwnItems
              person={props.person}
              onHelp={() => {
                close();
                props.onHelp();
              }}
            />
          </Extra>
        )}
      </Menu>
    </>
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
