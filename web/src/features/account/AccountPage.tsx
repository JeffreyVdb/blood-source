import { For, Show } from 'solid-js';
import type { Account, AccountData, May } from '../../api/shapes-people';
import { useActions, type Action } from '../../app/actions';
import { accountAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Heading, Page } from '../../app/Page';
import { counted } from '../../app/query';
import { usePage } from '../../app/use-page';
import { Avatar } from '../../design/Avatar';
import { Empty } from '../../design/Empty';
import { Icon } from '../../design/Icon';
import { RowsShape } from '../../design/Shape';
import { Time } from '../../design/Time';
import { Pick, REPOSITORY_SORTS, SearchList } from '../explore/ListTools';
import { Listed, RepositoryRows } from '../explore/Repositories';
import { HeatMap } from '../heat-map/HeatMap';
import { OrganisationHeat } from '../heat-map/OrganisationHeat';
import { Members } from './Members';
import './account.css';

/** `/{name}`: a person, an agent or an organisation. */
export default function AccountPage() {
  const page = usePage<AccountData>();
  return (
    <Answered page={page()} waiting={<RowsShape />}>
      {(data) => <Shown data={data()} />}
    </Answered>
  );
}

function Shown(props: { data: AccountData }) {
  const account = () => props.data.account;
  const isOrganisation = () => account().kind === 'organisation';
  const list = () => props.data.repositories;
  const hasNone = () => list().total === 0 && !props.data.q;
  useActions(() => actionsOf(props.data));
  return (
    <Page title={account().full_name || account().name} heading="own">
      <About account={account()} may={props.data.may} />
      <Show
        when={props.data.activity}
        fallback={
          <Show when={isOrganisation()}>
            <OrganisationHeat name={account().name} />
          </Show>
        }
      >
        {(activity) => <HeatMap name={account().name} activity={activity()} />}
      </Show>
      <div class={{ beside: hasAside(props.data) }}>
        <section class="stack" aria-labelledby="repositories">
          <div class="list-tools">
            <h2 class="title" id="repositories">
              {hasNone() ? 'Repositories' : counted(list().total, 'repository', 'repositories')}
            </h2>
            <Show when={!hasNone()}>
              <SearchList label="Find a repository" q={props.data.q} />
              <Pick
                label="Sort by"
                name="sort"
                value={props.data.sort}
                options={REPOSITORY_SORTS}
              />
            </Show>
          </div>
          <Listed
            list={list()}
            narrowed={props.data.q !== ''}
            thing="repository"
            q={props.data.q}
            none={<NoRepositories data={props.data} />}
          >
            <RepositoryRows items={list().items} without="owner" />
          </Listed>
        </section>
        <Show when={hasAside(props.data)}>
          <div class="stack">
            <Show when={props.data.members}>
              {(members) => (
                <Members organisation={account().name} members={members()} may={props.data.may} />
              )}
            </Show>
            <Show when={props.data.organisations.length > 0}>
              <Organisations data={props.data} />
            </Show>
          </div>
        </Show>
      </div>
    </Page>
  );
}

const hasAside = (data: AccountData) =>
  data.organisations.length > 0 || (data.members?.items.length ?? 0) > 0 || data.may.role !== null;

const createAddress = (name: string) => `/repo/create?owner=${encodeURIComponent(name)}`;
const settingsAddress = (account: Account) =>
  account.kind === 'organisation'
    ? `/org/${encodeURIComponent(account.name)}/settings`
    : '/user/settings';

function actionsOf({ account, may }: AccountData): Action[] {
  const group = account.name;
  return [
    ...(may.create
      ? [
          {
            words: 'New repository here',
            group,
            icon: 'plus',
            to: createAddress(account.name),
          } as const,
        ]
      : []),
    ...(may.settings
      ? [
          {
            words: 'Settings',
            group,
            icon: 'gear',
            keys: 'g s',
            to: settingsAddress(account),
          } as const,
        ]
      : []),
  ];
}

function About(props: { account: Account; may: May }) {
  const website = () =>
    /^https?:\/\//i.test(props.account.website) ? props.account.website : undefined;
  const hasFullName = () =>
    props.account.full_name !== '' && props.account.full_name !== props.account.name;
  return (
    <div class="profile">
      <Avatar
        account={props.account.name}
        name={props.account.full_name}
        agent={props.account.kind === 'agent'}
        large
      />
      <div class="profile-words">
        <Heading class="page-title address">
          <bdi>{props.account.full_name || props.account.name}</bdi>
        </Heading>
        <p class="profile-line">
          <Show when={hasFullName()}>
            <strong class="address">{props.account.name}</strong>
          </Show>
          <Show when={props.account.kind === 'agent'}>
            <span class="agent">
              <Show when={props.account.agent_of} fallback="Agent">
                {(person) => (
                  <>
                    Agent of <a href={accountAddress(person())}>{person()}</a>
                  </>
                )}
              </Show>
            </span>
          </Show>
          <Show when={props.account.private}>
            <span class="label">Private</span>
          </Show>
          <Show when={props.account.disabled}>
            <span class="label">Disabled</span>
          </Show>
        </p>
        <Show when={props.account.description}>
          <p class="prose address" dir="auto">
            {props.account.description}
          </p>
        </Show>
        <p class="profile-line muted">
          <Show when={props.account.location}>
            <bdi class="address">{props.account.location}</bdi>
          </Show>
          <Show when={website()}>
            {(address) => (
              <a class="address" href={address()} rel="nofollow noopener noreferrer external">
                {address()
                  .replace(/^https?:\/\//i, '')
                  .replace(/\/$/, '')}
              </a>
            )}
          </Show>
          <span>
            {props.account.kind === 'organisation' ? 'Created' : 'Joined'}{' '}
            <Time at={props.account.created_at} />
          </span>
        </p>
      </div>
      <Show when={props.may.create || props.may.settings}>
        <div class="profile-end">
          <Show when={props.may.settings}>
            <a class="button quiet" href={settingsAddress(props.account)}>
              <Icon name="gear" />
              Settings
            </a>
          </Show>
          <Show when={props.may.create}>
            <a class="button" href={createAddress(props.account.name)}>
              <Icon name="plus" />
              New repository
            </a>
          </Show>
        </div>
      </Show>
    </div>
  );
}

function NoRepositories(props: { data: AccountData }) {
  return (
    <Show
      when={props.data.may.create}
      fallback={<p class="sheet panel">There are no repositories here that you may see.</p>}
    >
      <Empty title="No repositories yet">
        <a class="button" href={createAddress(props.data.account.name)}>
          New repository
        </a>
      </Empty>
    </Show>
  );
}

function Organisations(props: { data: AccountData }) {
  return (
    <section class="sheet">
      <header>
        <h2>Organisations</h2>
      </header>
      <ul class="rows">
        <For each={props.data.organisations} keyed={(one) => one.name}>
          {(one) => (
            <li>
              <Avatar account={one().name} name={one().full_name} />
              <a class="cut" href={accountAddress(one().name)}>
                {one().name}
              </a>
            </li>
          )}
        </For>
      </ul>
    </section>
  );
}
