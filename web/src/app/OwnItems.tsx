import { createSignal, Show } from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/own';
import { signOut, type Person } from '../api/session';
import { Icon } from '../design/Icon';
import { useActions } from './actions';
import { accountAddress } from './addresses';
import { leaveTo } from './leave';

const starsOf = (name: string) => `${accountAddress(name)}?tab=stars`;

/** What is in the menu of whoever is signed in, and the same in the palette. */
export default function OwnItems(props: { person: Person; onHelp: () => void }) {
  useActions(() => [
    {
      words: t.yourPage,
      group: common.goTo,
      icon: 'person',
      to: accountAddress(props.person.name),
    },
    { words: t.stars, group: common.goTo, icon: 'star', to: starsOf(props.person.name) },
    { words: t.waitingForYou, group: common.goTo, icon: 'history', to: '/user/waiting' },
    { words: common.notifications, group: common.goTo, icon: 'bell', to: '/notifications' },
    { words: t.yourIssues, group: common.goTo, icon: 'issue', to: '/issues' },
    { words: t.yourMerges, group: common.goTo, icon: 'pull', to: '/pulls' },
    { words: t.yourSettings, group: common.goTo, icon: 'gear', to: '/user/settings' },
    ...(props.person.is_admin
      ? ([{ words: t.administration, group: common.goTo, icon: 'lock', to: '/admin' }] as const)
      : []),
  ]);
  return (
    <>
      <p class="menu-note">
        {common.signedInAs({ name: () => <strong class="address">{props.person.name}</strong> })}
      </p>
      <a href={accountAddress(props.person.name)}>
        <Icon name="person" />
        {t.yourPage}
      </a>
      <a href={starsOf(props.person.name)}>
        <Icon name="star" />
        {t.stars}
      </a>
      <a href="/user/waiting">
        <Icon name="history" />
        {t.waitingForYou}
      </a>
      <a href="/notifications">
        <Icon name="bell" />
        {common.notifications}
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
        {common.settings}
      </a>
      <Show when={props.person.is_admin}>
        <a href="/admin">
          <Icon name="lock" />
          {t.administration}
        </a>
      </Show>
      <button type="button" onClick={() => props.onHelp()}>
        <Icon name="keyboard" />
        {common.keyboardShortcuts}
      </button>
      <div class="menu-end">
        <SignOutButton />
      </div>
    </>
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
