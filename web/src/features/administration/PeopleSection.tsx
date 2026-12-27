import { useNavigate } from '@solidjs/router';
import { For, Show } from 'solid-js';
import { badText } from '../../api/client';
import { change } from '../../api/page';
import type { PeopleData, PersonLine } from '../../api/shapes-settings';
import { Avatar } from '../../design/Avatar';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { createSettingsForm } from '../settings/form';
import { Part } from '../settings/parts';
import { counted } from '../settings/words';
import { ADMIN, More, personAddress, Search, States } from './parts';

const STATES = [
  { state: '', words: 'All' },
  { state: 'administrators', words: 'Administrators' },
  { state: 'agents', words: 'Agents' },
  { state: 'disabled', words: 'Disabled' },
];

export default function PeopleSection(props: { data: PeopleData }) {
  return (
    <>
      <div class="list-head">
        <Search label="Part of a name" text={props.data.q} />
        <a class="button" href={`${ADMIN}/invitations`}>
          <Icon name="plus" />
          Invite somebody
        </a>
      </div>
      <States label="Which accounts" current={props.data.state} states={STATES} />
      <p class="muted" role="status">
        {counted(props.data.total, 'account')}
        {props.data.q && ` with “${props.data.q}” in the name`}
      </p>
      <Show when={props.data.people.length > 0} fallback={<p>No account fits.</p>}>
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
                  Since <Time at={person().created_at} />
                </span>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <More data={props.data} />
      <Part title="Without an invitation">
        <details>
          <summary>Create an account yourself</summary>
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
          agent
        </span>
      </Show>
      <Show when={props.person.admin}>
        <span class="label">Administrator</span>
      </Show>
      <Show when={props.person.disabled}>
        <span class="label">Disabled</span>
      </Show>
    </>
  );
}

function Create() {
  const navigate = useNavigate();
  const { busy, at, submit, keep } = createSettingsForm<'new-name' | 'new-full-name' | 'new-email'>(
    {
      check: (values) =>
        values['new-name'].trim()
          ? undefined
          : { at: 'new-name', text: 'Enter a name for the account.' },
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
      saved: 'The account is created.',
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
      <p class="prose">
        Nobody can sign in to the new account until whoever runs the server gives it a password,
        with <code>blood-source admin person set-password</code>. An invitation is easier: people
        choose their own name and password.
      </p>
      <FormError text={at('form')} />
      <TextField
        name="new-name"
        label="Account name"
        exact
        hint="Letters and digits, with - _ or . between them."
        error={at('new-name')}
      />
      <TextField name="new-full-name" label="Full name" error={at('new-full-name')} />
      <TextField
        name="new-email"
        label="Email address"
        type="email"
        exact
        hint="Not needed. With one, commits can be linked to the account."
        error={at('new-email')}
      />
      <SendButton busy={busy()} quiet>
        Create the account
      </SendButton>
    </form>
  );
}
