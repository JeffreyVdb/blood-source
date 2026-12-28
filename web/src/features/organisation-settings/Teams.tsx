import { useNavigate } from '@solidjs/router';
import { createSignal, For, Match, Show, Switch } from 'solid-js';
import * as accounts from '#texts/accounts';
import * as fields from '#texts/fields';
import * as list from '#texts/list';
import * as members from '#texts/organisation-settings';
import * as settings from '#texts/settings';
import * as t from '#texts/teams';
import { badText, type ApiError } from '../../api/client';
import { change } from '../../api/page';
import type { ListOf, Member, Team, TeamRepository, TeamsView } from '../../api/shapes-people';
import { accountAddress, repoAddress } from '../../app/addresses';
import { AccountField } from '../../design/AccountField';
import { Avatar } from '../../design/Avatar';
import { Choices, FormError, NameField, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Pages } from '../../design/Pages';
import { createAct } from '../settings/act';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, NotOffered, Part } from '../settings/parts';
import { PARTS, rightsInWords, unitsFrom } from './team-parts';
import './teams.css';

interface Props {
  organisation: string;
  view: TeamsView;
}

/** The teams of an organisation: all of them, a new one, or one with its members and repositories. */
export default function Teams(props: Props) {
  return (
    <div class="settings-main">
      <Switch fallback={<NewTeam organisation={props.organisation} />}>
        <Match when={props.view.list}>
          {(teams) => (
            <TeamList organisation={props.organisation} teams={teams()} most={props.view.most} />
          )}
        </Match>
        <Match when={props.view.one}>
          {(team) => <OneTeam organisation={props.organisation} team={team()} view={props.view} />}
        </Match>
      </Switch>
    </div>
  );
}

const here = (organisation: string) => `/org/${encodeURIComponent(organisation)}/settings/teams`;
const teamApi = (team: Team) => `/api/v1/teams/${team.id}`;
const again = { forget: [''] };

function TeamList(props: { organisation: string; teams: Team[]; most: number }) {
  return (
    <Part title={t.teams} about={t.about}>
      <Show
        when={props.teams.length < props.most}
        fallback={<NotOffered>{t.most({ count: props.most })}</NotOffered>}
      >
        <a class="button" href={`${here(props.organisation)}/new`}>
          <Icon name="plus" />
          {t.newTeam}
        </a>
      </Show>
      <Show when={props.teams.length > 0} fallback={<p class="muted">{t.none}</p>}>
        <ul class="sheet rows things">
          <For each={props.teams} keyed={(team) => team.id}>
            {(team) => (
              <li>
                <div class="thing">
                  <span class="thing-name">
                    <a href={`${here(props.organisation)}/${team().id}`}>
                      <bdi>{team().name}</bdi>
                    </a>
                  </span>
                  <Show when={team().description}>
                    <span dir="auto">{team().description}</span>
                  </Show>
                  <For each={rightsInWords(team().rights)}>
                    {(line) => <span class="muted">{line}</span>}
                  </For>
                </div>
                <div class="thing-ends small muted">
                  <span>{t.members({ count: team().members })}</span>
                  <span>
                    {team().all_repositories
                      ? t.all
                      : t.repositories({ count: team().repositories })}
                  </span>
                </div>
              </li>
            )}
          </For>
        </ul>
      </Show>
    </Part>
  );
}

type Field = 'name' | 'description' | 'repositories';

const whatIsWrong = (error: ApiError) => {
  if (error.code === 'team-name-taken' || error.code === 'bad-team-name')
    return { at: 'name' as const, text: error.message };
  if (badText(error) === 'description') return { at: 'description' as const, text: error.message };
  return undefined;
};

const sentFrom = (values: Record<string, string>) => ({
  name: values['name']?.trim(),
  description: values['description']?.trim(),
  includes_all_repositories: values['repositories'] === 'all',
  units_map: unitsFrom(values),
});

const nameMissing = ({ name }: Record<Field, string>) =>
  name.trim() ? undefined : { at: 'name' as const, text: t.enterName };

function NewTeam(props: { organisation: string }) {
  const navigate = useNavigate();
  let made: { id: number } | undefined;
  const { busy, at, submit, keep } = createSettingsForm<Field>({
    check: nameMissing,
    send: async (values) => {
      made = await change(
        'POST',
        `/api/v1/orgs/${encodeURIComponent(props.organisation)}/teams`,
        sentFrom(values),
        {
          ...again,
          read: (json) => json as { id: number },
        },
      );
    },
    explain: whatIsWrong,
    leaves: () => navigate(`${here(props.organisation)}/${made?.id ?? ''}`),
  });
  return (
    <Part title={t.newTeam} about={t.about}>
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TeamFields name={at('name')} description={at('description')} />
        <SendButton busy={busy()}>{t.create}</SendButton>
      </form>
    </Part>
  );
}

/** What a team is called, which repositories it is for, and what it gives there. */
function TeamFields(props: { team?: Team; name?: string; description?: string }) {
  const level = (part: (typeof PARTS)[number]['part']) => props.team?.rights[part] ?? 'none';
  return (
    <>
      <TextField name="name" label={t.name} value={props.team?.name} error={props.name} />
      <TextField
        name="description"
        label={fields.description}
        value={props.team?.description}
        error={props.description}
      />
      <Choices
        name="repositories"
        label={t.whichRepositories}
        value={props.team?.all_repositories ? 'all' : 'some'}
        options={[
          { value: 'some', words: t.some, hint: t.someHint },
          { value: 'all', words: t.all, hint: t.allHint },
        ]}
      />
      <table class="rights">
        <caption>{t.rights}</caption>
        <thead>
          <tr>
            <th scope="col">{t.part}</th>
            <th scope="col">{t.noRight}</th>
            <th scope="col">{t.reading}</th>
            <th scope="col">{t.writing}</th>
          </tr>
        </thead>
        <tbody>
          <For each={PARTS}>
            {({ part, words }) => (
              <tr>
                <th scope="row">{words}</th>
                <For
                  each={[
                    { value: 'none', level: t.noRight },
                    { value: 'read', level: t.reading },
                    { value: 'write', level: t.writing },
                  ]}
                >
                  {(one) => (
                    <td>
                      <label>
                        <input
                          type="radio"
                          name={`right-${part}`}
                          value={one.value}
                          defaultChecked={level(part) === one.value}
                          aria-label={t.chooseFor({ part: words, level: one.level })}
                        />
                      </label>
                    </td>
                  )}
                </For>
              </tr>
            )}
          </For>
        </tbody>
      </table>
      <div class="team-hints small muted">
        <p>{t.whatReadingIs}</p>
        <p>{t.mergesNeedCode}</p>
        <p>{t.notThereYet}</p>
      </div>
    </>
  );
}

function OneTeam(props: { organisation: string; team: Team; view: TeamsView }) {
  const navigate = useNavigate();
  const [isDeleting, setDeleting] = createSignal(false);
  const { busy, at, submit, keep } = createSettingsForm<Field>({
    check: nameMissing,
    send: (values) => change('PATCH', teamApi(props.team), sentFrom(values), again),
    saved: t.saved,
    explain: whatIsWrong,
  });
  const remove = async () => {
    const list = here(props.organisation);
    await change('DELETE', teamApi(props.team), undefined, again);
    navigate(list);
  };
  return (
    <>
      <p>
        <a href={here(props.organisation)}>{t.teams}</a>
        <span class="crumb-slash">/</span>
        <bdi>{props.team.name}</bdi>
      </p>
      <Show when={props.view.members}>
        {(members) => (
          <TeamMembers organisation={props.organisation} team={props.team} members={members()} />
        )}
      </Show>
      <Show
        when={props.view.repositories}
        fallback={<Part title={t.repositoriesOf} about={t.allOfThem} />}
      >
        {(repositories) => (
          <TeamRepositories
            organisation={props.organisation}
            team={props.team}
            repositories={repositories()}
          />
        )}
      </Show>
      <Part title={t.settings}>
        <form class="form" ref={keep} onSubmit={submit} novalidate>
          <FormError text={at('form')} />
          <TeamFields team={props.team} name={at('name')} description={at('description')} />
          <SendButton busy={busy()}>{settings.save}</SendButton>
        </form>
      </Part>
      <Part title={t.deleteThis} about={t.deleteAbout}>
        <button class="button quiet" type="button" onClick={() => setDeleting(true)}>
          {t.deleteThis}
        </button>
      </Part>
      <Show when={isDeleting()}>
        <Confirm
          title={t.deleteThis}
          action={t.deleteThis}
          act={remove}
          done={t.wasDeleted({ name: props.team.name })}
          onClose={() => setDeleting(false)}
        >
          <p>
            <strong class="address">{props.team.name}</strong>
          </p>
          <p>{t.deleteAbout}</p>
        </Confirm>
      </Show>
    </>
  );
}

function TeamMembers(props: { organisation: string; team: Team; members: ListOf<Member> }) {
  const act = createAct();
  const address = (name: string) => `${teamApi(props.team)}/members/${encodeURIComponent(name)}`;
  const { busy, at, submit, keep } = createSettingsForm<'member'>({
    check: ({ member }) => (member.trim() ? undefined : { at: 'member', text: fields.enterName }),
    send: ({ member }) => change('PUT', address(member.trim()), undefined, again),
    adds: true,
    saved: t.memberAdded,
    explain: (error) => ({
      at: 'member',
      text: error.status === 404 ? members.nobody : error.message,
    }),
  });
  const remove = (name: string) => {
    const path = address(name);
    return act.run(name, () => change('DELETE', path, undefined, again), t.memberRemoved({ name }));
  };
  return (
    <Part title={t.membersOf} about={t.membersAbout}>
      <form class="line-form" ref={keep} onSubmit={submit} novalidate>
        <AccountField
          name="member"
          label={fields.accountName}
          organisation={props.organisation}
          error={at('member') ?? at('form')}
        />
        <SendButton busy={busy()}>{settings.add}</SendButton>
      </form>
      <FormError text={act.error()} />
      <Show when={props.members.items.length > 0} fallback={<p class="muted">{t.noMembers}</p>}>
        <ul class="sheet rows things">
          <For each={props.members.items} keyed={(member) => member.name}>
            {(member) => (
              <li>
                <Avatar account={member().name} name={member().full_name} agent={member().agent} />
                <div class="thing">
                  <span class="thing-name">
                    <a href={accountAddress(member().name)}>{member().name}</a>
                    <Show when={member().agent}>
                      <span class="agent">{accounts.agent}</span>
                    </Show>
                  </span>
                  <span class="muted">{list[member().role]}</span>
                </div>
                <ActButton
                  label={t.leavesTeam({ name: member().name })}
                  busy={act.busy(member().name)}
                  onClick={() => void remove(member().name)}
                >
                  {settings.remove}
                </ActButton>
              </li>
            )}
          </For>
        </ul>
        <Pages page={props.members.page} more={props.members.more} />
      </Show>
    </Part>
  );
}

function TeamRepositories(props: {
  organisation: string;
  team: Team;
  repositories: ListOf<TeamRepository>;
}) {
  const act = createAct();
  const address = (name: string) =>
    `${teamApi(props.team)}/repos/${encodeURIComponent(props.organisation)}/${encodeURIComponent(name)}`;
  const { busy, at, submit, keep } = createSettingsForm<'repository'>({
    check: ({ repository }) =>
      repository.trim() ? undefined : { at: 'repository', text: t.enterRepository },
    send: ({ repository }) => change('PUT', address(repository.trim()), undefined, again),
    adds: true,
    saved: t.repositoryAdded,
    explain: (error) => ({
      at: 'repository',
      text: error.status === 404 ? t.noRepository : error.message,
    }),
  });
  const remove = (name: string) => {
    const path = address(name);
    return act.run(
      name,
      () => change('DELETE', path, undefined, again),
      t.repositoryRemoved({ name }),
    );
  };
  return (
    <Part title={t.repositoriesOf}>
      <form class="line-form" ref={keep} onSubmit={submit} novalidate>
        <NameField
          name="repository"
          label={t.repositoryName}
          autocomplete="off"
          error={at('repository') ?? at('form')}
        />
        <SendButton busy={busy()}>{settings.add}</SendButton>
      </form>
      <FormError text={act.error()} />
      <Show
        when={props.repositories.items.length > 0}
        fallback={<p class="muted">{t.noRepositories}</p>}
      >
        <ul class="sheet rows things">
          <For each={props.repositories.items} keyed={(repo) => repo.name}>
            {(repo) => (
              <li>
                <Icon name={repo().private ? 'lock' : 'repo'} />
                <div class="thing">
                  <span class="thing-name">
                    <a href={repoAddress(repo())}>{repo().name}</a>
                  </span>
                </div>
                <ActButton
                  label={t.takeRepository({ name: repo().name })}
                  busy={act.busy(repo().name)}
                  onClick={() => void remove(repo().name)}
                >
                  {settings.remove}
                </ActButton>
              </li>
            )}
          </For>
        </ul>
        <Pages
          page={props.repositories.page}
          more={props.repositories.more}
          name="repositories"
          label={t.pagesOfRepositories}
        />
      </Show>
    </Part>
  );
}
