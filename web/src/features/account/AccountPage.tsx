import { For, Show } from 'solid-js';
import * as common from '#texts/common';
import * as browse from '#texts/browse';
import * as accounts from '#texts/accounts';
import * as list from '#texts/list';
import * as t from '#texts/account';
import type { Account, AccountData, May } from '../../api/shapes-people';
import { useActions, type Action } from '../../app/actions';
import { accountAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Heading, Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Avatar } from '../../design/Avatar';
import { Empty } from '../../design/Empty';
import { Icon } from '../../design/Icon';
import { RowsShape } from '../../design/Shape';
import { Tabs } from '../../design/Tabs';
import { Time } from '../../design/Time';
import { SearchList } from '../explore/ListTools';
import { Pick, REPOSITORY_SORTS } from '../explore/Pick';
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
  const repositories = () => props.data.repositories;
  const hasNone = () => repositories().total === 0 && !props.data.q;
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
          <Show when={!isOrganisation()}>
            <Tabs label={t.lists} tabs={tabsOf(props.data)} />
          </Show>
          <div class="list-tools">
            <h2 class="title" id="repositories">
              {hasNone() ? t.repositories : browse.repositories({ count: repositories().total })}
            </h2>
            <Show when={!hasNone()}>
              <SearchList label={browse.findRepository} q={props.data.q} />
              <Pick
                label={browse.sortBy}
                name="sort"
                value={props.data.sort}
                options={REPOSITORY_SORTS}
              />
            </Show>
          </div>
          <Listed
            list={repositories()}
            narrowed={props.data.q !== ''}
            q={props.data.q}
            noSuch={browse.noSuchRepository}
            noneFits={browse.noRepositoryFits}
            none={
              <Show when={props.data.tab} fallback={<NoRepositories data={props.data} />}>
                <p class="sheet panel">{noneIn(props.data)}</p>
              </Show>
            }
          >
            <RepositoryRows
              items={repositories().items}
              without={props.data.tab ? undefined : 'owner'}
            />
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

/** What somebody watches is only on their own page. */
function tabsOf({ account, may, tab }: AccountData) {
  const at = accountAddress(account.name);
  const one = (name: AccountData['tab'], words: string, icon: 'repo' | 'star' | 'bell') => ({
    words,
    icon,
    to: name ? `${at}?tab=${name}` : at,
    current: tab === name,
  });
  return [
    one('', t.repositories, 'repo'),
    one('stars', t.stars, 'star'),
    ...(may.own ? [one('watching', t.watching, 'bell')] : []),
  ];
}

const noneIn = ({ account, may, tab }: AccountData) =>
  tab === 'watching' ? t.noWatching : may.own ? t.noStars : t.noStarsToSee({ name: account.name });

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
            words: t.newRepositoryHere,
            group,
            icon: 'plus',
            to: createAddress(account.name),
          } as const,
        ]
      : []),
    ...(may.settings
      ? [
          {
            words: common.settings,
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
              <Show when={props.account.agent_of} fallback={accounts.agent}>
                {(person) => (
                  <>
                    {t.agentOf({
                      person: () => <a href={accountAddress(person())}>{person()}</a>,
                    })}
                  </>
                )}
              </Show>
            </span>
          </Show>
          <Show when={props.account.private}>
            <span class="label">{list.isPrivate}</span>
          </Show>
          <Show when={props.account.disabled}>
            <span class="label">{browse.disabled}</span>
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
            {(props.account.kind === 'organisation' ? t.created : t.joined)({
              time: () => <Time at={props.account.created_at} />,
            })}
          </span>
        </p>
      </div>
      <Show when={props.may.create || props.may.settings}>
        <div class="profile-end">
          <Show when={props.may.settings}>
            <a class="button quiet" href={settingsAddress(props.account)}>
              <Icon name="gear" />
              {common.settings}
            </a>
          </Show>
          <Show when={props.may.create}>
            <a class="button" href={createAddress(props.account.name)}>
              <Icon name="plus" />
              {common.newRepository}
            </a>
          </Show>
        </div>
      </Show>
    </div>
  );
}

function NoRepositories(props: { data: AccountData }) {
  return (
    <Show when={props.data.may.create} fallback={<p class="sheet panel">{t.noneToSee}</p>}>
      <Empty title={t.none}>
        <a class="button" href={createAddress(props.data.account.name)}>
          {common.newRepository}
        </a>
      </Empty>
    </Show>
  );
}

function Organisations(props: { data: AccountData }) {
  return (
    <section class="sheet">
      <header>
        <h2>{t.organisations}</h2>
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
