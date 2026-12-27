import { For, Show } from 'solid-js';
import * as t from '#texts/repository-settings';
import * as settings from '#texts/settings';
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
  { value: 'read', words: t.roleRead },
  { value: 'write', words: t.roleWrite },
  { value: 'admin', words: t.roleAdmin },
];
const roleWords = (role: Role) => ROLES.find(({ value }) => value === role)?.words ?? role;
const hasRole = (name: string, role: Role) =>
  ({ read: t.hasRoleRead, write: t.hasRoleWrite, admin: t.hasRoleAdmin })[role]({ name });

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
        title={t.collaborators}
        about={
          <>
            {repo().private ? t.collaboratorsOfPrivate : t.collaboratorsOfPublic}
            <Show when={repo().owner_kind === 'organisation'}>
              {' '}
              {t.membersToo({ organisation: repo().owner })}
            </Show>
          </>
        }
      >
        <Show when={!repo().archived} fallback={<Closed />}>
          <Add data={props.data} />
        </Show>
        <List data={props.data} />
      </Part>
      <Part title={t.rolesTitle}>
        <dl class="facts sheet">
          <div>
            <dt>{t.roleRead}</dt>
            <dd>{t.roleReadAbout}</dd>
          </div>
          <div>
            <dt>{t.roleWrite}</dt>
            <dd>{t.roleWriteAbout}</dd>
          </div>
          <div>
            <dt>{t.roleAdmin}</dt>
            <dd>{t.roleAdminAbout}</dd>
          </div>
        </dl>
        <p class="muted prose">{t.rolesOwner}</p>
      </Part>
    </>
  );
}

const Closed = () => <NotOffered>{t.collaboratorsClosed}</NotOffered>;

function Add(props: { data: CollaboratorsData }) {
  const { busy, at, submit, keep } = createSettingsForm<'person' | 'role'>({
    check: ({ person }) => {
      const name = person.trim().toLowerCase();
      if (!name) return { at: 'person', text: t.enterAccount };
      if (name === props.data.repo.owner.toLowerCase()) return { at: 'person', text: t.isOwner };
      if (props.data.collaborators.some((one) => one.name.toLowerCase() === name))
        return {
          at: 'person',
          text: t.isListed,
        };
      return undefined;
    },
    send: ({ person, role }) => setRole(props.data.repo, person.trim(), role as Role),
    adds: true,
    saved: t.collaboratorAdded,
    explain: (error) =>
      error.status === 404
        ? { at: 'person', text: t.noAccount }
        : error.status === 422
          ? { at: 'person', text: error.message }
          : undefined,
  });
  return (
    <form class="line-form" ref={keep} onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <AccountField name="person" label={t.accountLabel} error={at('person')} />
      <SelectField name="role" label={t.role} options={ROLES} value="write" />
      <SendButton busy={busy()}>{settings.add}</SendButton>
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
      hasRole(person.name, role),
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
      t.collaboratorRemoved({ name: person.name }),
    );
  };

  return (
    <>
      <FormError text={act.error()} />
      <Show
        when={props.data.collaborators.length > 0}
        fallback={<p class="muted">{t.noCollaborators}</p>}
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
                        {settings.agent}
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
                      aria-label={t.roleOf({ name: person().name })}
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
                      label={t.removeAccount({ name: person().name })}
                      busy={act.busy(`remove ${person().name}`)}
                      onClick={() => void remove(person())}
                    >
                      {settings.remove}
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
