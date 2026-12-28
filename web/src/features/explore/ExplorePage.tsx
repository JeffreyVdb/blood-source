import { useLocation } from '@solidjs/router';
import { For, Match, Show, Switch } from 'solid-js';
import * as common from '#texts/common';
import * as browse from '#texts/browse';
import * as accounts from '#texts/accounts';
import * as list from '#texts/list';
import * as t from '#texts/explore';
import type {
  AccountLine,
  AccountsData,
  ExploreData,
  RepositoriesData,
} from '../../api/shapes-people';
import { Answered } from '../../app/Answered';
import { accountAddress } from '../../app/addresses';
import { useActions } from '../../app/actions';
import { Page } from '../../app/Page';
import { withQuery } from '../../app/query';
import { useSession } from '../../app/session';
import { usePage } from '../../app/use-page';
import { Avatar } from '../../design/Avatar';
import { RowsShape } from '../../design/Shape';
import { Tabs } from '../../design/Tabs';
import { SearchList } from './ListTools';
import { Pick, REPOSITORY_SORTS } from './Pick';
import { Listed, RepositoryRows } from './Repositories';

const TABS = [
  { words: t.repositories, section: 'repos', icon: 'repo', keys: 'g r' },
  { words: t.people, section: 'users', icon: 'person', keys: 'g u' },
  { words: t.organisations, section: 'organizations', icon: 'people', keys: 'g o' },
] as const;

/** `/explore/{repos,users,organizations}`: everything here that whoever asks may see. */
export default function ExplorePage() {
  const page = usePage<ExploreData>();
  useActions(() =>
    TABS.map((tab) => ({
      words: tab.words,
      group: common.explore,
      icon: tab.icon,
      keys: tab.keys,
      to: `/explore/${tab.section}`,
    })),
  );
  return (
    <Answered page={page()} waiting={<RowsShape title={common.explore} />}>
      {(data) => (
        <Page title={common.explore}>
          <Tabs
            label={common.explore}
            tabs={TABS.map((tab) => ({
              words: tab.words,
              icon: tab.icon,
              to: `/explore/${tab.section}`,
              current: data().section === tab.section,
            }))}
          />
          <Switch>
            <Match when={asRepositories(data())}>{(now) => <Repositories data={now()} />}</Match>
            <Match when={asAccounts(data())}>{(now) => <Accounts data={now()} />}</Match>
          </Switch>
        </Page>
      )}
    </Answered>
  );
}

const asRepositories = (data: ExploreData) => (data.section === 'repos' ? data : undefined);
const asAccounts = (data: ExploreData) => (data.section === 'repos' ? undefined : data);

function Repositories(props: { data: RepositoriesData }) {
  const location = useLocation();
  const { session } = useSession();
  const filters = () => [
    { value: 'all', words: t.all },
    // Strangers see public ones only, so there is nothing to choose.
    ...(session().person
      ? [
          { value: 'public', words: t.onlyPublic },
          { value: 'private', words: t.onlyPrivate },
        ]
      : []),
    { value: 'active', words: t.notArchived },
    { value: 'archived', words: t.archived },
    { value: 'templates', words: t.templates },
  ];
  return (
    <>
      <div class="list-tools">
        <SearchList label={browse.findRepository} q={props.data.q} />
        <Pick label={t.show} name="show" value={props.data.show} options={filters()} />
        <Pick
          label={browse.sortBy}
          name="sort"
          value={props.data.sort}
          options={REPOSITORY_SORTS}
        />
      </div>
      <Show when={props.data.topic}>
        <p>
          {t.withTopic({ topic: () => <strong>{props.data.q}</strong> })}{' '}
          <a href={withQuery(location, { topic: undefined, page: undefined })}>{t.everywhere}</a>
        </p>
      </Show>
      <p class="list-count muted num">
        {browse.repositories({ count: props.data.repositories.total })}
      </p>
      <Listed
        list={props.data.repositories}
        narrowed={props.data.q !== '' || props.data.show !== 'all'}
        q={props.data.q}
        noSuch={browse.noSuchRepository}
        noneFits={browse.noRepositoryFits}
        none={<p class="sheet panel">{t.noRepositories}</p>}
      >
        <RepositoryRows items={props.data.repositories.items} />
      </Listed>
    </>
  );
}

const ACCOUNT_SORTS = [
  { value: 'name', words: browse.byName },
  { value: 'newest', words: browse.newest },
];

function Accounts(props: { data: AccountsData }) {
  const isPeople = () => props.data.section === 'users';
  return (
    <>
      <div class="list-tools">
        <SearchList label={isPeople() ? t.findPerson : t.findOrganisation} q={props.data.q} />
        <Show when={isPeople()}>
          <Pick
            label={t.show}
            name="show"
            value={props.data.show}
            options={[
              { value: 'all', words: t.all },
              { value: 'people', words: t.onlyPeople },
              { value: 'agents', words: t.onlyAgents },
            ]}
          />
        </Show>
        <Pick label={browse.sortBy} name="sort" value={props.data.sort} options={ACCOUNT_SORTS} />
      </div>
      <p class="list-count muted num">
        {isPeople()
          ? t.accounts({ count: props.data.accounts.total })
          : t.organisationCount({ count: props.data.accounts.total })}
      </p>
      <Listed
        list={props.data.accounts}
        narrowed={props.data.q !== '' || props.data.show !== 'all'}
        q={props.data.q}
        noSuch={isPeople() ? t.noSuchAccount : t.noSuchOrganisation}
        noneFits={isPeople() ? t.noAccountFits : t.noOrganisationFits}
        none={<p class="sheet panel">{t.noOrganisations}</p>}
      >
        <ul class="rows sheet entries">
          <For each={props.data.accounts.items} keyed={(account) => account.name}>
            {(account) => <AccountRow account={account()} />}
          </For>
        </ul>
      </Listed>
    </>
  );
}

function AccountRow(props: { account: AccountLine }) {
  return (
    <li>
      <Avatar
        account={props.account.name}
        name={props.account.full_name}
        agent={props.account.kind === 'agent'}
      />
      <div class="entry">
        <p class="entry-name">
          <a href={accountAddress(props.account.name)}>{props.account.name}</a>
          <Show when={props.account.full_name && props.account.full_name !== props.account.name}>
            <span class="entry-full" dir="auto">
              {props.account.full_name}
            </span>
          </Show>
          <Show when={props.account.kind === 'agent'}>
            <span class="agent">
              {props.account.agent_of
                ? accounts.agentOf({ person: props.account.agent_of })
                : accounts.agent}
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
          <p class="entry-about" dir="auto">
            {props.account.description}
          </p>
        </Show>
      </div>
    </li>
  );
}
