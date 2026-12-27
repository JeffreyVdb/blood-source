import { For, Show } from 'solid-js';
import { change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { Collaborator, CollaboratorsData, Role } from '../../api/shapes-settings';
import { accountAddress, repoAddress } from '../../app/addresses';
import { AccountField } from '../../design/AccountField';
import { Avatar } from '../../design/Avatar';
import { FormError, SelectField, SendButton } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { createAct } from '../settings/act';
import { createSettingsForm } from '../settings/form';
import { ActButton, NotOffered, Part } from '../settings/parts';
import { repoApi } from './api';

const ROLES: { value: Role; words: string }[] = [
  { value: 'read', words: 'Read' },
  { value: 'write', words: 'Write' },
  { value: 'admin', words: 'Administer' },
];
const roleWords = (role: Role) => ROLES.find(({ value }) => value === role)?.words ?? role;

const setRole = (repo: Repo, name: string, permission: Role) =>
  change(
    'PUT',
    `${repoApi(repo)}/collaborators/${encodeURIComponent(name)}`,
    { permission },
    {
      forget: [repoAddress(repo)],
    },
  );

export default function PeopleSection(props: { data: CollaboratorsData }) {
  const repo = () => props.data.repo;
  return (
    <>
      <Part
        title="Collaborators"
        about={
          <>
            {repo().private
              ? 'The repository is private: only its owner, those listed here and the administrators of the server see it.'
              : 'Everybody can read this repository. Those listed here can do more.'}
            {repo().owner_kind === 'organisation' &&
              ` Members of ${repo().owner} have the role that the organisation gives them, and are not listed.`}
          </>
        }
      >
        <Show when={!repo().archived} fallback={<Closed />}>
          <Add data={props.data} />
        </Show>
        <List data={props.data} />
      </Part>
      <Part title="What each role can do">
        <dl class="facts sheet">
          <div>
            <dt>Read</dt>
            <dd>See and clone it, also while it is private</dd>
          </div>
          <div>
            <dt>Write</dt>
            <dd>Also push, and make and delete branches and tags</dd>
          </div>
          <div>
            <dt>Administer</dt>
            <dd>Also change its settings and its collaborators</dd>
          </div>
        </dl>
        <p class="muted prose">
          Renaming, transferring, archiving, deleting and making it public stay with its owner.
        </p>
      </Part>
    </>
  );
}

const Closed = () => (
  <NotOffered>The repository is archived, so its collaborators can’t be changed.</NotOffered>
);

function Add(props: { data: CollaboratorsData }) {
  const { busy, at, submit, keep } = createSettingsForm<'person' | 'role'>({
    check: ({ person }) => {
      const name = person.trim().toLowerCase();
      if (!name) return { at: 'person', text: 'Enter the name of an account.' };
      if (name === props.data.repo.owner.toLowerCase())
        return { at: 'person', text: 'This is the owner, who can do everything already.' };
      if (props.data.collaborators.some((one) => one.name.toLowerCase() === name))
        return {
          at: 'person',
          text: 'This account is in the list already. Change its role there.',
        };
      return undefined;
    },
    send: ({ person, role }) => setRole(props.data.repo, person.trim(), role as Role),
    adds: true,
    saved: 'The collaborator is added.',
    explain: (error) =>
      error.status === 404
        ? { at: 'person', text: 'There is no account with this name.' }
        : error.status === 422
          ? { at: 'person', text: error.message }
          : undefined,
  });
  return (
    <form class="line-form" ref={keep} onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <AccountField name="person" label="Name of the account" error={at('person')} />
      <SelectField name="role" label="Role" options={ROLES} value="write" />
      <SendButton busy={busy()}>Add</SendButton>
    </form>
  );
}

function List(props: { data: CollaboratorsData }) {
  const act = createAct();
  const change = async (person: Collaborator, role: Role, select: HTMLSelectElement) => {
    const { repo } = props.data;
    await act.run(
      `role ${person.name}`,
      () => setRole(repo, person.name, role),
      `${person.name} has the role ${roleWords(role)} now.`,
    );
    // When it failed, the field says again what is true.
    const now = props.data.collaborators.find(({ name }) => name === person.name);
    if (now) select.value = now.permission;
  };
  const remove = (person: Collaborator) => {
    const { repo } = props.data;
    return act.run(
      `remove ${person.name}`,
      () => removeOne(repo, person.name),
      `${person.name} is no longer a collaborator.`,
    );
  };

  return (
    <>
      <FormError text={act.error()} />
      <Show
        when={props.data.collaborators.length > 0}
        fallback={<p class="muted">Nobody was added to this repository.</p>}
      >
        <ul class="sheet rows things">
          <For each={props.data.collaborators} keyed={(person) => person.name}>
            {(person) => (
              <li>
                <Avatar account={person().name} name={person().full_name} agent={person().agent} />
                <div class="thing">
                  <span class="thing-name">
                    <a href={accountAddress(person().name)}>{person().name}</a>
                    <Show when={person().agent}>
                      <span class="agent">
                        <Icon name="agent" />
                        agent
                      </span>
                    </Show>
                  </span>
                  <Show when={person().full_name}>
                    <span class="muted">
                      <bdi>{person().full_name}</bdi>
                    </span>
                  </Show>
                </div>
                <Show
                  when={!props.data.repo.archived}
                  fallback={<span class="muted">{roleWords(person().permission)}</span>}
                >
                  <div class="thing-ends">
                    <select
                      class="input"
                      aria-label={`Role of ${person().name}`}
                      onChange={(event) =>
                        void change(
                          person(),
                          event.currentTarget.value as Role,
                          event.currentTarget,
                        )
                      }
                    >
                      <For each={ROLES}>
                        {(role) => (
                          <option value={role.value} selected={role.value === person().permission}>
                            {role.words}
                          </option>
                        )}
                      </For>
                    </select>
                    <ActButton
                      label={`Remove ${person().name}`}
                      busy={act.busy(`remove ${person().name}`)}
                      onClick={() => void remove(person())}
                    >
                      Remove
                    </ActButton>
                  </div>
                </Show>
              </li>
            )}
          </For>
        </ul>
      </Show>
    </>
  );
}

const removeOne = (repo: Repo, name: string) =>
  change('DELETE', `${repoApi(repo)}/collaborators/${encodeURIComponent(name)}`, undefined, {
    forget: [repoAddress(repo)],
  });
