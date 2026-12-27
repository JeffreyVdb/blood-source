import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/account-settings';
import * as settings from '#texts/settings';
import { change } from '../../api/page';
import type { Email, EmailsData } from '../../api/shapes-settings';
import { FormError, SendButton, TextField } from '../../design/Field';

import { createAct } from '../settings/act';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, EmailState, NotOffered, Part } from '../settings/parts';
import { belongsTo } from '../settings/words';
import { accountApi } from './api';

/** Commits are counted for whoever has the confirmed address in them, so other pages change too. */
const changeEmail: (
  ...what: [method: 'POST' | 'PUT' | 'DELETE', path: string, body?: object]
) => Promise<undefined> = (method, path, body) => change(method, path, body, { forget: [''] });

export default function EmailsSection(props: { data: EmailsData }) {
  return (
    <>
      <Part title={t.yourAddresses}>
        <List data={props.data} />
      </Part>
      <Part title={t.addAddress}>
        <Show
          when={props.data.emails.length < props.data.most}
          fallback={<NotOffered>{t.mostAddresses({ count: props.data.most })}</NotOffered>}
        >
          <Add />
        </Show>
      </Part>
      <Part title={t.whyConfirm}>
        <p class="prose">{t.whyConfirmAbout}</p>
        <p class="prose">{props.data.provider ? t.howConfirmedWithProvider : t.howConfirmed}</p>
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
      t.mainNow({ address: email.address }),
    );
  };
  const confirm = (email: Email) => {
    const to = path(email, 'confirmed');
    return act.run(
      `confirm ${email.id}`,
      () => changeEmail('PUT', to),
      settings.addressConfirmed({ address: email.address }),
    );
  };

  return (
    <>
      <FormError text={act.error()} />
      <Show when={props.data.emails.length > 0} fallback={<p class="muted">{t.noAddress}</p>}>
        <ul class="sheet rows things">
          <For each={props.data.emails} keyed={(email) => email.id}>
            {(email) => (
              <li>
                <div class="thing">
                  <span class="thing-name">
                    <span>{email().address}</span>
                    <Show when={email().main}>
                      <span class="label">{settings.mainAddress}</span>
                    </Show>
                  </span>
                  <EmailState email={email()} />
                </div>
                <div class="thing-ends">
                  <Show when={props.data.admin && !email().confirmed_at}>
                    <ActButton
                      label={settings.confirmAddress({ address: email().address })}
                      busy={act.busy(`confirm ${email().id}`)}
                      onClick={() => void confirm(email())}
                    >
                      {settings.confirm}
                    </ActButton>
                  </Show>
                  <Show when={!email().main}>
                    <Show when={email().confirmed_at}>
                      <ActButton
                        label={t.makeAddressMain({ address: email().address })}
                        busy={act.busy(`main ${email().id}`)}
                        onClick={() => void makeMain(email())}
                      >
                        {t.makeMain}
                      </ActButton>
                    </Show>
                    <ActButton
                      label={t.removeAddress({ address: email().address })}
                      onClick={() => setRemoving(email())}
                    >
                      {settings.remove}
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
            title={t.removeAddressTitle}
            action={t.removeTheAddress}
            act={() => changeEmail('DELETE', '/api/v1/user/emails', { emails: [email.address] })}
            done={t.addressRemoved}
            onClose={() => setRemoving(undefined)}
          >
            <p>{t.removeAddressAbout({ address: () => <strong>{email.address}</strong> })}</p>
            <Show when={email.confirmed_at}>
              <p>{t.removeConfirmed}</p>
            </Show>
          </Confirm>
        )}
      </Show>
    </>
  );
}

function Add() {
  const { busy, at, submit, keep } = createSettingsForm<'email'>({
    check: ({ email }) => (email.trim() ? undefined : { at: 'email', text: t.enterAddress }),
    send: ({ email }) => changeEmail('POST', '/api/v1/user/emails', { emails: [email.trim()] }),
    adds: true,
    saved: t.addressAdded,
    explain: belongsTo('email'),
  });
  return (
    <form class="line-form" ref={keep} onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <TextField
        name="email"
        label={settings.emailAddress}
        type="email"
        exact
        error={at('email')}
      />
      <SendButton busy={busy()}>{settings.add}</SendButton>
    </form>
  );
}
