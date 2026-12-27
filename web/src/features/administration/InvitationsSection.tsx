import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/administration';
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
      <Part title={t.invite} about={t.inviteAbout}>
        <Invite />
      </Part>
      <Part title={t.allInvitations}>
        <Show
          when={props.data.invitations.length > 0}
          fallback={<p class="muted">{t.noInvitations}</p>}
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
                      {invitation().email ?? t.forWhoever}
                      <Show when={invitation().is_admin}>
                        <span class="label">{t.administrator}</span>
                      </Show>
                    </span>
                    <span>
                      <What invitation={invitation()} />
                    </span>
                    <span class="muted">
                      <Made invitation={invitation()} />
                    </span>
                  </div>
                  <Show when={isOpen(invitation())}>
                    <ActButton
                      label={revokeInWords(invitation())}
                      onClick={() => setRevoking(invitation())}
                    >
                      {t.revoke}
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
            title={t.revokeTitle}
            action={t.revokeIt}
            act={() =>
              change('DELETE', `${INVITATIONS}/${invitation.id}`, undefined, { forget: [HERE] })
            }
            done={t.invitationRevoked}
            onClose={() => setRevoking(undefined)}
          >
            <p>{t.revokeAbout}</p>
          </Confirm>
        )}
      </Show>
    </>
  );
}

const isOpen = (i: Invited) =>
  !i.accepted_at && !i.revoked_at && Date.parse(i.expires_at) > Date.now();

const revokeInWords = ({ email }: Invited) => (email ? t.revokeFor({ email }) : t.revokeForWhoever);

function Made(props: { invitation: Invited }) {
  const words = () => {
    const { created_at, created_by: name } = props.invitation;
    const time = () => <Time at={created_at} />;
    return name ? t.invitationMadeBy({ time, name }) : t.invitationMade({ time });
  };
  return <>{words()}</>;
}

/** What became of an invitation, and when. */
function What(props: { invitation: Invited }) {
  const words = () => {
    const { accepted_at, accepted_by: name, revoked_at, expires_at } = props.invitation;
    const time = () => <Time at={accepted_at ?? revoked_at ?? expires_at} />;
    if (accepted_at) {
      const person = () => <a href={personAddress(name ?? '')}>{name}</a>;
      return name ? t.invitationAcceptedBy({ time, person }) : t.invitationAccepted({ time });
    }
    if (revoked_at) return t.invitationRevokedAt({ time });
    return isOpen(props.invitation) ? t.invitationOpen({ time }) : t.invitationEnded({ time });
  };
  return <>{words()}</>;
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
      const address = url ?? `${window.location.origin}/invite#${code}`;
      setMade({ text: address });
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
            title={t.invitationIsMade}
            about={t.copyLinkNow}
            text={made.text}
            copy={t.copyLink}
          />
        )}
      </Show>
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="email"
          label={t.onlyForAddress}
          type="email"
          exact
          hint={t.onlyForAddressHint}
          error={at('email')}
        />
        <Choices
          name="role"
          label={t.become}
          value="person"
          options={[
            { value: 'person', words: t.becomePerson },
            {
              value: 'admin',
              words: t.becomeAdministrator,
              hint: t.becomeAdministratorHint,
            },
          ]}
        />
        <SelectField
          name="days"
          label={t.validFor}
          value="7"
          options={[
            { value: '1', words: t.aDay },
            { value: '7', words: t.days({ count: 7 }) },
            { value: '30', words: t.days({ count: 30 }) },
          ]}
          error={at('days')}
        />
        <SendButton busy={busy()}>{t.makeInvitation}</SendButton>
      </form>
    </>
  );
}
