import { createSignal, For, Show } from 'solid-js';
import { change } from '../../api/page';
import type { Email, EmailsData } from '../../api/shapes-settings';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { createAct } from '../settings/act';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, NotOffered, Part } from '../settings/parts';
import { belongsTo } from '../settings/words';
import { accountApi } from './api';

/** Commits are counted for whoever has the confirmed address in them, so other pages change too. */
const changeEmail: (
  ...what: [method: 'POST' | 'PUT' | 'DELETE', path: string, body?: object]
) => Promise<undefined> = (method, path, body) => change(method, path, body, { forget: [''] });

export default function EmailsSection(props: { data: EmailsData }) {
  return (
    <>
      <Part title="Your addresses">
        <List data={props.data} />
      </Part>
      <Part title="Add an address">
        <Show
          when={props.data.emails.length < props.data.most}
          fallback={
            <NotOffered>You have {props.data.most} addresses, and that is the most.</NotOffered>
          }
        >
          <Add />
        </Show>
      </Part>
      <Part title="Why confirming matters">
        <p class="prose">
          Commits carry the email address of who wrote them. Only a confirmed address links them to
          you: your name beside a commit, and your days on the calendar of commits. Otherwise
          anybody could claim the work of somebody else.
        </p>
        <p class="prose">
          This server sends no email. An address is confirmed{' '}
          <Show when={props.data.provider} fallback="by an administrator of this server.">
            when you connect a sign-in with the identity provider that vouches for it, or by an
            administrator of this server.
          </Show>
        </p>
      </Part>
    </>
  );
}

function List(props: { data: EmailsData }) {
  const act = createAct();
  const [removing, setRemoving] = createSignal<Email>();
  const path = (email: Email, what: 'main' | 'confirmed') =>
    `${accountApi(props.data.name)}/emails/${email.id}/${what}`;
  const makeMain = (email: Email) => {
    const to = path(email, 'main');
    return act.run(
      `main ${email.id}`,
      () => changeEmail('PUT', to),
      `${email.address} is your main address now.`,
    );
  };
  const confirm = (email: Email) => {
    const to = path(email, 'confirmed');
    return act.run(
      `confirm ${email.id}`,
      () => changeEmail('PUT', to),
      `${email.address} is confirmed.`,
    );
  };

  return (
    <>
      <FormError text={act.error()} />
      <Show
        when={props.data.emails.length > 0}
        fallback={<p class="muted">Your account has no address yet.</p>}
      >
        <ul class="sheet rows things">
          <For each={props.data.emails} keyed={(email) => email.id}>
            {(email) => (
              <li>
                <div class="thing">
                  <span class="thing-name">
                    <span>{email().address}</span>
                    <Show when={email().main}>
                      <span class="label">Main address</span>
                    </Show>
                  </span>
                  <EmailState email={email()} />
                </div>
                <div class="thing-ends">
                  <Show when={props.data.admin && !email().confirmed_at}>
                    <ActButton
                      label={`Confirm ${email().address}`}
                      busy={act.busy(`confirm ${email().id}`)}
                      onClick={() => void confirm(email())}
                    >
                      Confirm
                    </ActButton>
                  </Show>
                  <Show when={!email().main}>
                    <Show when={email().confirmed_at}>
                      <ActButton
                        label={`Make ${email().address} the main address`}
                        busy={act.busy(`main ${email().id}`)}
                        onClick={() => void makeMain(email())}
                      >
                        Make it the main one
                      </ActButton>
                    </Show>
                    <ActButton
                      label={`Remove ${email().address}`}
                      onClick={() => setRemoving(email())}
                    >
                      Remove
                    </ActButton>
                  </Show>
                </div>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <Show when={removing()} keyed>
        {(email) => (
          <Confirm
            title="Remove this address?"
            action="Remove the address"
            act={() => changeEmail('DELETE', '/api/v1/user/emails', { emails: [email.address] })}
            done="The address is removed."
            onClose={() => setRemoving(undefined)}
          >
            <p>
              <strong>{email.address}</strong> no longer belongs to you here, and commits with it
              are no longer linked to you. The commits stay as they are.
            </p>
            <Show when={email.confirmed_at}>
              <p>If you add it again, it has to be confirmed again.</p>
            </Show>
          </Confirm>
        )}
      </Show>
    </>
  );
}

/** Whether an address is confirmed: with a sign and in words. */
export function EmailState(props: { email: Email }) {
  return (
    <Show
      when={props.email.confirmed_at}
      fallback={
        <span class="muted email-state">
          <Icon name="issue" />
          Not confirmed
        </span>
      }
    >
      <span class="muted email-state">
        <Icon name="check" />
        Confirmed
      </span>
    </Show>
  );
}

function Add() {
  const { busy, at, submit, keep } = createSettingsForm<'email'>({
    check: ({ email }) =>
      email.trim() ? undefined : { at: 'email', text: 'Enter an email address.' },
    send: ({ email }) => changeEmail('POST', '/api/v1/user/emails', { emails: [email.trim()] }),
    adds: true,
    saved: 'The address is added. It still has to be confirmed.',
    explain: belongsTo('email'),
  });
  return (
    <form class="line-form" ref={keep} onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <TextField name="email" label="Email address" type="email" exact error={at('email')} />
      <SendButton busy={busy()}>Add</SendButton>
    </form>
  );
}
