import { createSignal, For, Show } from 'solid-js';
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
      toast(`${member.name} is ${role === 'owner' ? 'an owner' : `a ${role}`} now.`);
    } catch (error) {
      field.value = member.role;
      setWrong(`${member.name}: ${inWords(error)}`);
    }
  };

  return (
    <div class="beside">
      <section class="stack" aria-label="Members">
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
                      <span class="agent">Agent</span>
                    </Show>
                  </p>
                  <p class="small muted">
                    Added <Time at={member().since} />
                  </p>
                </div>
                <div class="member-tools">
                  <select
                    class="input"
                    aria-label={`Role of ${member().name}`}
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
                        ? `Leave ${organisation()}`
                        : `Remove ${member().name}`
                    }
                    onClick={() =>
                      member().name === session().person?.name
                        ? setLeaving(true)
                        : setRemoving(member())
                    }
                  >
                    {member().name === session().person?.name ? 'Leave' : 'Remove'}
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
    check: ({ member }) => (member.trim() ? undefined : { at: 'member', text: 'Enter a name.' }),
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
      toast(`${name} is in ${props.organisation} now.`);
      const field = document.querySelector<HTMLInputElement>('#member');
      if (field) field.value = '';
    },
    explain: (error) => ({
      at: 'member',
      text: error.status === 404 ? 'Nobody here has this name.' : error.message,
    }),
  });
  return (
    <section class="sheet">
      <header>
        <h2>Add somebody</h2>
      </header>
      <form class="form panel" onSubmit={submit} novalidate>
        <AccountField
          name="member"
          label="Account name"
          hint="A person, or an agent of somebody who is in it."
          organisation={props.organisation}
          error={at('member') ?? at('form')}
        />
        <Choices name="role" label="Role" value="reader" options={ROLES} />
        <SendButton busy={busy()}>Add</SendButton>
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
      toast(`${props.member.name} was removed.`);
      props.onClose();
    },
  });
  return (
    <Dialog title={`Remove ${props.member.name}`} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit}>
        <FormError text={at('form')} />
        <p>
          <strong class="address">{props.member.name}</strong>
          {props.member.agent ? ' loses' : ' and their agents lose'} what a member may do in{' '}
          {props.organisation}. What they have pushed stays.
        </p>
        <div class="choices">
          <SendButton busy={busy()}>Remove</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            <Icon name="close" />
            Cancel
          </button>
        </div>
      </form>
    </Dialog>
  );
}
