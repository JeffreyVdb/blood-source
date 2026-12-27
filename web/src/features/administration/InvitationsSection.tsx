import { createSignal, For, Show } from 'solid-js';
import { BASE, change } from '../../api/page';
import { readText } from '../../api/session';
import type { InvitationsData, Invited } from '../../api/shapes-settings';
import { Choices, FormError, SelectField, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, Part, ShownOnce } from '../settings/parts';
import { More, personAddress } from './parts';

const INVITATIONS = `${BASE}/invitations`;
const HERE = '/admin/invitations';

export default function InvitationsSection(props: { data: InvitationsData }) {
  const [revoking, setRevoking] = createSignal<Invited>();
  return (
    <>
      <Part
        title="Invite somebody"
        about="An invitation is a link that creates one account. Send it to them yourself: this server sends no email."
      >
        <Invite />
      </Part>
      <Part title="All invitations">
        <Show
          when={props.data.invitations.length > 0}
          fallback={<p class="muted">Nobody was invited yet.</p>}
        >
          <ul class="sheet rows things">
            <For each={props.data.invitations} keyed={(invitation) => invitation.id}>
              {(invitation) => (
                <li>
                  <Icon
                    name={
                      invitation().accepted_at ? 'check' : isOpen(invitation()) ? 'wait' : 'close'
                    }
                  />
                  <div class="thing">
                    <span class="thing-name">
                      {invitation().email ?? 'For whoever has the link'}
                      <Show when={invitation().is_admin}>
                        <span class="label">Administrator</span>
                      </Show>
                    </span>
                    <span>
                      <What invitation={invitation()} />
                    </span>
                    <span class="muted">
                      Made <Time at={invitation().created_at} /> by{' '}
                      {invitation().created_by ?? 'the command line, or somebody who is gone'}
                    </span>
                  </div>
                  <Show when={isOpen(invitation())}>
                    <ActButton
                      label={`Revoke the invitation for ${invitation().email ?? 'whoever has the link'}`}
                      onClick={() => setRevoking(invitation())}
                    >
                      Revoke
                    </ActButton>
                  </Show>
                </li>
              )}
            </For>
          </ul>
        </Show>
        <More data={props.data} />
      </Part>
      <Show when={revoking()} keyed>
        {(invitation) => (
          <Confirm
            title="Revoke this invitation?"
            action="Revoke it"
            act={() =>
              change('DELETE', `${INVITATIONS}/${invitation.id}`, undefined, { forget: [HERE] })
            }
            done="The invitation is revoked."
            onClose={() => setRevoking(undefined)}
          >
            <p>Its link stops working at once. You can make a new invitation at any time.</p>
          </Confirm>
        )}
      </Show>
    </>
  );
}

const isOpen = (i: Invited) =>
  !i.accepted_at && !i.revoked_at && Date.parse(i.expires_at) > Date.now();

function What(props: { invitation: Invited }) {
  return (
    <Show
      when={props.invitation.accepted_at}
      fallback={
        <Show
          when={props.invitation.revoked_at}
          fallback={
            <>
              {isOpen(props.invitation) ? 'Open, ends ' : 'Ended '}
              <Time at={props.invitation.expires_at} />
            </>
          }
        >
          {(at) => (
            <>
              Revoked <Time at={at()} />
            </>
          )}
        </Show>
      }
    >
      {(at) => (
        <>
          Accepted <Time at={at()} />
          <Show when={props.invitation.accepted_by}>
            {(name) => (
              <>
                {' '}
                by <a href={personAddress(name())}>{name()}</a>
              </>
            )}
          </Show>
        </>
      )}
    </Show>
  );
}

function Invite() {
  const [made, setMade] = createSignal<{ text: string }>();
  const { busy, at, submit, keep } = createSettingsForm<'email' | 'role' | 'days'>({
    send: async ({ email, role, days }) => {
      const { code, url } = await change(
        'POST',
        INVITATIONS,
        {
          ...(email.trim() ? { email: email.trim() } : {}),
          is_admin: role === 'admin',
          days: Number(days),
        },
        {
          forget: [HERE],
          read: (json) => ({
            code: readText(json, 'code'),
            url: (json as { url: string | null }).url,
          }),
        },
      );
      // Without public_url in the settings, the server does not know its own address. We do.
      setMade({ text: url ?? `${window.location.origin}/invite#${code}` });
    },
    adds: true,
    explain: (error) =>
      error.status === 422 || error.status === 409
        ? { at: /valid for/.test(error.message) ? 'days' : 'email', text: error.message }
        : undefined,
  });
  return (
    <>
      <Show when={made()} keyed>
        {(made) => (
          <ShownOnce
            title="The invitation is made."
            about="Copy the link now. It is not shown again, and whoever has it can use it once."
            text={made.text}
            copy="Copy the link"
          />
        )}
      </Show>
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="email"
          label="Only for this email address"
          type="email"
          exact
          hint="Not needed. With one, only a sign-in with the identity provider that confirms this address can accept it."
          error={at('email')}
        />
        <Choices
          name="role"
          label="What they become"
          value="person"
          options={[
            { value: 'person', words: 'A person like others' },
            {
              value: 'admin',
              words: 'An administrator',
              hint: 'They see and change everything on this server.',
            },
          ]}
        />
        <SelectField
          name="days"
          label="Valid for"
          value="7"
          options={[
            { value: '1', words: 'A day' },
            { value: '7', words: '7 days' },
            { value: '30', words: '30 days' },
          ]}
          error={at('days')}
        />
        <SendButton busy={busy()}>Make an invitation</SendButton>
      </form>
    </>
  );
}
