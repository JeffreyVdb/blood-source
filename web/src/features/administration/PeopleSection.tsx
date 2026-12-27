import { useNavigate } from '@solidjs/router';
import { For, Show } from 'solid-js';
import * as t from '#texts/administration';
import * as settings from '#texts/settings';
import * as fields from '#texts/fields';
import { badText } from '../../api/client';
import { change } from '../../api/page';
import type { PeopleData, PersonLine } from '../../api/shapes-settings';
import { Avatar } from '../../design/Avatar';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { createSettingsForm } from '../settings/form';
import { Part } from '../settings/parts';

import { ADMIN, More, personAddress, Search, States } from './parts';

const STATES = [
  { state: '', words: t.allAccounts },
  { state: 'administrators', words: t.administrators },
  { state: 'agents', words: settings.agents },
  { state: 'disabled', words: t.disabledAccounts },
];

export default function PeopleSection(props: { data: PeopleData }) {
  return (
    <>
      <div class="list-head">
        <Search label={t.searchPeople} text={props.data.q} />
        <a class="button" href={`${ADMIN}/invitations`}>
          <Icon name="plus" />
          {t.invite}
        </a>
      </div>
      <States label={t.whichAccounts} current={props.data.state} states={STATES} />
      <p class="muted" role="status">
        {props.data.q
          ? t.countAccountsWith({ count: props.data.total, words: props.data.q })
          : t.countAccounts({ count: props.data.total })}
      </p>
      <Show when={props.data.people.length > 0} fallback={<p>{t.noAccountFits}</p>}>
        <ul class="sheet rows things">
          <For each={props.data.people} keyed={(person) => person.name}>
            {(person) => (
              <li>
                <Avatar account={person().name} name={person().full_name} agent={person().agent} />
                <div class="thing">
                  <span class="thing-name">
                    <a href={personAddress(person().name)}>{person().name}</a>
                    <Standing person={person()} />
                  </span>
                  <Show when={person().full_name}>
                    <span class="muted">
                      <bdi>{person().full_name}</bdi>
                    </span>
                  </Show>
                </div>
                <span class="muted">
                  {t.since({ time: () => <Time at={person().created_at} /> })}
                </span>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <More data={props.data} />
      <Part title={t.withoutInvitation}>
        <details>
          <summary>{t.createYourself}</summary>
          <Create />
        </details>
      </Part>
    </>
  );
}

/** What is special about an account, in words. */
export function Standing(props: { person: PersonLine }) {
  return (
    <>
      <Show when={props.person.agent}>
        <span class="agent">
          <Icon name="agent" />
          {settings.agent}
        </span>
      </Show>
      <Show when={props.person.admin}>
        <span class="label">{t.administrator}</span>
      </Show>
      <Show when={props.person.disabled}>
        <span class="label">{settings.disabled}</span>
      </Show>
    </>
  );
}

const SET_PASSWORD = 'blood-source admin person set-password';

function Create() {
  const navigate = useNavigate();
  const { busy, at, submit, keep } = createSettingsForm<'new-name' | 'new-full-name' | 'new-email'>(
    {
      check: (values) =>
        values['new-name'].trim() ? undefined : { at: 'new-name', text: t.enterAccountName },
      send: async (values) => {
        const name = values['new-name'].trim();
        await change(
          'POST',
          '/api/v1/admin/users',
          {
            username: name,
            full_name: values['new-full-name'].trim(),
            email: values['new-email'].trim(),
          },
          { forget: [ADMIN] },
        );
        navigate(personAddress(name));
      },
      saved: t.accountCreated,
      explain: (error) => {
        if (![409, 422].includes(error.status)) return undefined;
        const field =
          error.code === 'bad-email' || error.code === 'email-taken'
            ? 'new-email'
            : badText(error) === 'full-name'
              ? 'new-full-name'
              : 'new-name';
        return { at: field, text: error.message };
      },
    },
  );
  return (
    <form class="form" ref={keep} onSubmit={submit} novalidate>
      <p class="prose">{t.createAbout({ command: () => <code>{SET_PASSWORD}</code> })}</p>
      <FormError text={at('form')} />
      <TextField
        name="new-name"
        label={fields.accountName}
        exact
        hint={settings.accountNameHint}
        error={at('new-name')}
      />
      <TextField name="new-full-name" label={fields.fullName} error={at('new-full-name')} />
      <TextField
        name="new-email"
        label={settings.emailAddress}
        type="email"
        exact
        hint={t.createEmailHint}
        error={at('new-email')}
      />
      <SendButton busy={busy()} quiet>
        {t.createAccount}
      </SendButton>
    </form>
  );
}
