import { useNavigate } from '@solidjs/router';
import { createSignal, For, Show } from 'solid-js';
import { BASE, change, forgetOnLeaving } from '../../api/page';
import type { Email, PersonData } from '../../api/shapes-settings';
import { accountAddress } from '../../app/addresses';
import { Avatar } from '../../design/Avatar';
import { ConfirmByName } from '../../design/ConfirmByName';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Time } from '../../design/Time';
import { toast } from '../../design/toast';
import { EmailState } from '../account-settings/EmailsSection';
import { createAct } from '../settings/act';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, NotOffered, Part } from '../settings/parts';
import { belongsTo, counted } from '../settings/words';
import { ADMIN, personAddress } from './parts';
import { Standing } from './PeopleSection';

const userApi = (name: string) => `/api/v1/admin/users/${encodeURIComponent(name)}`;

/** `/admin/people/{name}` */
export default function PersonSection(props: { data: PersonData }) {
  const person = () => props.data.person;
  return (
    <>
      <div class="person-head">
        <Avatar account={person().name} name={person().full_name} agent={person().agent} large />
        <div class="thing">
          <span class="thing-name">
            <a href={ADMIN}>People and agents</a> / <strong>{person().name}</strong>
            <Standing person={person()} />
          </span>
          <Show when={person().full_name}>
            <span>
              <bdi>{person().full_name}</bdi>
            </span>
          </Show>
          <span class="muted">
            Since <Time at={person().created_at} />,{' '}
            {props.data.repositories === 0
              ? 'without repositories'
              : counted(props.data.repositories, 'repository', 'repositories')}
            . <a href={accountAddress(person().name)}>Public page</a>
          </span>
          <Show when={props.data.belongs_to}>
            {(owner) => (
              <span class="muted">
                Agent of <a href={personAddress(owner())}>{owner()}</a>
              </span>
            )}
          </Show>
        </div>
      </div>
      <Show when={props.data.agents.length > 0}>
        <Part title="Agents">
          <ul class="choices">
            <For each={props.data.agents}>
              {(name) => (
                <li>
                  <a href={personAddress(name)}>{name}</a>
                </li>
              )}
            </For>
          </ul>
        </Part>
      </Show>
      <Show when={!person().agent}>
        <Emails data={props.data} />
        <Role data={props.data} />
      </Show>
      <Rename data={props.data} />
      <Disable data={props.data} />
      <Delete data={props.data} />
    </>
  );
}

function Emails(props: { data: PersonData }) {
  const act = createAct();
  const confirm = (email: Email) => {
    const { name } = props.data.person;
    return act.run(
      `confirm ${email.id}`,
      () =>
        change(
          'PUT',
          `${BASE}/accounts/${encodeURIComponent(name)}/emails/${email.id}/confirmed`,
          undefined,
          { forget: [''] },
        ),
      `${email.address} is confirmed.`,
    );
  };
  return (
    <Part
      title="Email addresses"
      about="Confirm an address only if you know that it belongs to this person. From then on, commits with it are linked to them."
    >
      <FormError text={act.error()} />
      <Show
        when={props.data.emails.length > 0}
        fallback={<p class="muted">The account has no address.</p>}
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
                <Show when={!email().confirmed_at}>
                  <ActButton
                    label={`Confirm ${email().address}`}
                    busy={act.busy(`confirm ${email().id}`)}
                    onClick={() => void confirm(email())}
                  >
                    Confirm
                  </ActButton>
                </Show>
              </li>
            )}
          </For>
        </ul>
      </Show>
    </Part>
  );
}

/** Changes the account, and forgets what the administration knows of it. */
const changePerson = (name: string, body: object) =>
  change('PATCH', userApi(name), body, { forget: [ADMIN] });

function Role(props: { data: PersonData }) {
  const [asking, setAsking] = createSignal(false);
  const person = () => props.data.person;
  return (
    <Part
      title="Administrator"
      about={
        person().admin
          ? `${person().name} administers this server.`
          : 'Administrators see and change every repository, also private ones, and all accounts. They can’t sign in as somebody else.'
      }
    >
      <Show
        when={!(props.data.me && person().admin)}
        fallback={
          <NotOffered>
            Another administrator has to take this from you, so that nobody does it by accident.
          </NotOffered>
        }
      >
        <button class="button quiet" type="button" onClick={() => setAsking(true)}>
          {person().admin ? 'Take administration away' : 'Make an administrator'}
        </button>
      </Show>
      <Show when={asking()}>
        <Confirm
          title={person().admin ? 'Take administration away?' : 'Make an administrator?'}
          action={person().admin ? 'Take it away' : 'Make an administrator'}
          act={() => changePerson(person().name, { admin: !person().admin })}
          done={
            person().admin
              ? `${person().name} is no longer an administrator.`
              : `${person().name} is an administrator now.`
          }
          onClose={() => setAsking(false)}
        >
          <p>
            <Show
              when={person().admin}
              fallback={
                <>
                  <strong>{person().name}</strong> can then read and change everything on this
                  server, also private repositories, and take your role away.
                </>
              }
            >
              <strong>{person().name}</strong> keeps the account and the roles in repositories and
              organisations.
            </Show>
          </p>
        </Confirm>
      </Show>
    </Part>
  );
}

function Rename(props: { data: PersonData }) {
  const navigate = useNavigate();
  const { busy, at, submit, keep } = createSettingsForm<'new-username'>({
    check: (values) => {
      const name = values['new-username'].trim();
      if (!name) return { at: 'new-username', text: 'Enter a name for the account.' };
      if (name === props.data.person.name)
        return { at: 'new-username', text: 'This is the name it has now.' };
      return undefined;
    },
    send: async (values) => {
      const name = values['new-username'].trim();
      await change(
        'POST',
        `${userApi(props.data.person.name)}/rename`,
        { new_username: name },
        { forget: [] },
      );
      forgetOnLeaving();
      navigate(personAddress(name), { replace: true });
    },
    saved: 'The account has its new name.',
    explain: belongsTo('new-username'),
  });
  return (
    <Part
      title="Account name"
      about="They sign in with the new name from then on, so tell them. The old addresses go on working until somebody else takes the old name."
    >
      <form class="line-form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="new-username"
          label="Account name"
          exact
          value={props.data.person.name}
          error={at('new-username')}
        />
        <SendButton busy={busy()} quiet>
          Rename
        </SendButton>
      </form>
    </Part>
  );
}

function Disable(props: { data: PersonData }) {
  const act = createAct();
  const [asking, setAsking] = createSignal(false);
  const person = () => props.data.person;
  const enable = () => {
    const { name } = person();
    return act.run(
      'enable',
      () => changePerson(name, { active: true }),
      `${name} can sign in again.`,
    );
  };
  return (
    <Part
      title={person().disabled ? 'Enable' : 'Disable'}
      about={
        person().disabled
          ? 'The account is disabled: nobody can sign in to it, and its tokens and keys do not work.'
          : 'Shuts somebody out without deleting anything. You can take that back at any time.'
      }
    >
      <FormError text={act.error()} />
      <Show when={!props.data.me} fallback={<NotOffered>This is your own account.</NotOffered>}>
        <Show
          when={person().disabled}
          fallback={
            <button class="button quiet" type="button" onClick={() => setAsking(true)}>
              Disable the account
            </button>
          }
        >
          <ActButton busy={act.busy('enable')} onClick={() => void enable()}>
            Enable the account
          </ActButton>
        </Show>
      </Show>
      <Show when={asking()}>
        <Confirm
          title="Disable this account?"
          action="Disable the account"
          act={() => changePerson(person().name, { active: false })}
          done={`${person().name} is disabled.`}
          onClose={() => setAsking(false)}
        >
          <p>
            <strong>{person().name}</strong> is signed out everywhere at once
            {person().agent ? '' : ', and their agents stop working too'}. Tokens and SSH keys no
            longer let anybody in. Repositories stay where they are.
          </p>
        </Confirm>
      </Show>
    </Part>
  );
}

function Delete(props: { data: PersonData }) {
  const navigate = useNavigate();
  const [asking, setAsking] = createSignal(false);
  const person = () => props.data.person;
  const remove = async () => {
    const { name } = person();
    await change('DELETE', userApi(name), undefined, { forget: [] });
    setAsking(false);
    toast(`The account ${name} is deleted.`);
    forgetOnLeaving();
    navigate(ADMIN);
  };
  return (
    <Part
      title="Delete"
      about="Takes the account away. Commits stay, and whoever runs the server can restore the account for 30 days."
    >
      <Show when={!props.data.me} fallback={<NotOffered>This is your own account.</NotOffered>}>
        <Show
          when={props.data.repositories === 0}
          fallback={
            <NotOffered>
              It still owns {counted(props.data.repositories, 'repository', 'repositories')}.
              Transfer or delete them first, so that nothing is lost.
            </NotOffered>
          }
        >
          <button class="button quiet" type="button" onClick={() => setAsking(true)}>
            Delete the account
          </button>
        </Show>
      </Show>
      <Show when={asking()}>
        <ConfirmByName
          title="Delete this account?"
          name={person().name}
          action="Delete the account"
          act={remove}
          onClose={() => setAsking(false)}
        >
          <p>
            It is signed out everywhere, its tokens and SSH keys stop working, and its agents go
            with it.
          </p>
        </ConfirmByName>
      </Show>
    </Part>
  );
}
