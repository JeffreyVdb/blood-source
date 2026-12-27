import { createSignal, For, Show } from 'solid-js';
import * as fields from '#texts/fields';
import * as accounts from '#texts/accounts';
import * as own from '#texts/members';
import * as t from '#texts/organisation-settings';
import * as settings from '#texts/settings';
import { inWords } from '../../api/client';
import { change } from '../../api/page';
import type { ListOf, Member, OrganisationSettingsData, Role } from '../../api/shapes-people';
import { accountAddress } from '../../app/addresses';
import { createForm } from '../../app/form';
import { useSession } from '../../app/session';
import { AccountField } from '../../design/AccountField';
import { Avatar } from '../../design/Avatar';
import { Dialog } from '../../design/Dialog';
import { Choices, FormError, SendButton } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Pages } from '../../design/Pages';
import { Time } from '../../design/Time';
import { toast } from '../../design/toast';
import { LeaveOrganisation } from '../account/LeaveOrganisation';
import { ROLES } from '../account/roles';
import { pagesOf } from './addresses';

const memberPath = (organisation: string, name: string) =>
  `/api/blood-source/v1/organisations/${encodeURIComponent(organisation)}/members/${encodeURIComponent(name)}`;

/** Said after somebody got another role. */
const NOW = { owner: t.isOwner, writer: t.isWriter, reader: t.isReader };

/** Who is in an organisation and with which role, and adding somebody. */
export function MembersSettings(props: {
  data: OrganisationSettingsData;
  members: ListOf<Member>;
}) {
  const { session } = useSession();
  const organisation = () => props.data.account.name;
  const [wrong, setWrong] = createSignal<string>();
  const [removing, setRemoving] = createSignal<Member>();
  const [leaving, setLeaving] = createSignal(false);

  const setRole = async (member: Member, field: HTMLSelectElement) => {
    setWrong(undefined);
    const role = field.value as Role;
    try {
      await change(
        'PUT',
        memberPath(organisation(), member.name),
        { role },
        {
          forget: [...pagesOf(organisation()), accountAddress(member.name)],
        },
      );
      toast(NOW[role]({ name: member.name }));
    } catch (error) {
      field.value = member.role;
      setWrong(`${member.name}: ${inWords(error)}`);
    }
  };

  return (
    <div class="beside">
      <section class="stack" aria-label={t.members}>
        <FormError text={wrong()} />
        <ul class="rows sheet members">
          <For each={props.members.items} keyed={(member) => member.name}>
            {(member) => (
              <li>
                <Avatar account={member().name} name={member().full_name} agent={member().agent} />
                <div class="entry">
                  <p class="entry-name">
                    <a href={accountAddress(member().name)}>{member().name}</a>
                    <Show when={member().agent}>
                      <span class="agent">{accounts.agent}</span>
                    </Show>
                  </p>
                  <p class="small muted">{t.added({ time: () => <Time at={member().since} /> })}</p>
                </div>
                <div class="member-tools">
                  <select
                    class="input"
                    aria-label={t.roleOf({ name: member().name })}
                    onChange={(event) => void setRole(member(), event.currentTarget)}
                  >
                    <For each={ROLES}>
                      {(role) => (
                        <option value={role.value} selected={role.value === member().role}>
                          {role.words}
                        </option>
                      )}
                    </For>
                  </select>
                  <button
                    class="button quiet"
                    type="button"
                    aria-label={
                      member().name === session().person?.name
                        ? own.leaveOrganisation({ organisation: organisation() })
                        : t.removeMember({ name: member().name })
                    }
                    onClick={() =>
                      member().name === session().person?.name
                        ? setLeaving(true)
                        : setRemoving(member())
                    }
                  >
                    {member().name === session().person?.name ? own.leave : settings.remove}
                  </button>
                </div>
              </li>
            )}
          </For>
        </ul>
        <Pages page={props.members.page} more={props.members.more} />
      </section>
      <AddMember organisation={organisation()} />
      <Show when={removing()}>
        {(member) => (
          <Remove
            organisation={organisation()}
            member={member()}
            onClose={() => setRemoving(undefined)}
          />
        )}
      </Show>
      <Show when={leaving()}>
        <LeaveOrganisation organisation={organisation()} onClose={() => setLeaving(false)} />
      </Show>
    </div>
  );
}

function AddMember(props: { organisation: string }) {
  const { busy, at, submit } = createForm<'member' | 'role'>({
    check: ({ member }) => (member.trim() ? undefined : { at: 'member', text: fields.enterName }),
    send: async (values) => {
      const name = values.member.trim();
      await change(
        'PUT',
        memberPath(props.organisation, name),
        { role: values.role },
        {
          forget: [...pagesOf(props.organisation), accountAddress(name)],
        },
      );
      toast(t.isIn({ name, organisation: props.organisation }));
      const field = document.querySelector<HTMLInputElement>('#member');
      if (field) field.value = '';
    },
    explain: (error) => ({
      at: 'member',
      text: error.status === 404 ? t.nobody : error.message,
    }),
  });
  return (
    <section class="sheet">
      <header>
        <h2>{t.addSomebody}</h2>
      </header>
      <form class="form panel" onSubmit={submit} novalidate>
        <AccountField
          name="member"
          label={fields.accountName}
          hint={t.addHint}
          organisation={props.organisation}
          error={at('member') ?? at('form')}
        />
        <Choices name="role" label={t.role} value="reader" options={ROLES} />
        <SendButton busy={busy()}>{settings.add}</SendButton>
      </form>
    </section>
  );
}

function Remove(props: { organisation: string; member: Member; onClose: () => void }) {
  const { busy, at, submit } = createForm<never>({
    send: async () => {
      await change('DELETE', memberPath(props.organisation, props.member.name), undefined, {
        forget: [...pagesOf(props.organisation), accountAddress(props.member.name)],
      });
      toast(t.removed({ name: props.member.name }));
      props.onClose();
    },
  });
  return (
    <Dialog title={t.removeMember({ name: props.member.name })} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit}>
        <FormError text={at('form')} />
        <p>
          {(props.member.agent ? t.removeAgentHint : t.removeHint)({
            name: () => <strong class="address">{props.member.name}</strong>,
            organisation: props.organisation,
          })}
        </p>
        <div class="choices">
          <SendButton busy={busy()}>{settings.remove}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            <Icon name="close" />
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
