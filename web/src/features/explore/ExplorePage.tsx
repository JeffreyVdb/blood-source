import { For, Match, Show, Switch } from 'solid-js';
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
import { counted } from '../../app/query';
import { useSession } from '../../app/session';
import { usePage } from '../../app/use-page';
import { Avatar } from '../../design/Avatar';
import { RowsShape } from '../../design/Shape';
import { Tabs } from '../../design/Tabs';
import { Pick, REPOSITORY_SORTS, SearchList } from './ListTools';
import { Listed, RepositoryRows } from './Repositories';

const TABS = [
  { words: 'Repositories', section: 'repos', icon: 'repo', keys: 'g r' },
  { words: 'People and agents', section: 'users', icon: 'person', keys: 'g u' },
  { words: 'Organisations', section: 'organizations', icon: 'people', keys: 'g o' },
] as const;

/** `/explore/{repos,users,organizations}`: everything here that whoever asks may see. */
export default function ExplorePage() {
  const page = usePage<ExploreData>();
  useActions(() =>
    TABS.map((tab) => ({
      words: tab.words,
      group: 'Explore',
      icon: tab.icon,
      keys: tab.keys,
      to: `/explore/${tab.section}`,
    })),
  );
  return (
    <Answered page={page()} waiting={<RowsShape title="Explore" />}>
      {(data) => (
        <Page title="Explore">
          <Tabs
            label="Explore"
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
  const { session } = useSession();
  const filters = () => [
    { value: 'all', words: 'All' },
    // Strangers see public ones only, so there is nothing to choose.
    ...(session().person
      ? [
          { value: 'public', words: 'Public' },
          { value: 'private', words: 'Private' },
        ]
      : []),
    { value: 'active', words: 'Not archived' },
    { value: 'archived', words: 'Archived' },
  ];
  return (
    <>
      <div class="list-tools">
        <SearchList label="Find a repository" q={props.data.q} />
        <Pick label="Show" name="show" value={props.data.show} options={filters()} />
        <Pick label="Sort by" name="sort" value={props.data.sort} options={REPOSITORY_SORTS} />
      </div>
      <p class="list-count muted num">
        {counted(props.data.repositories.total, 'repository', 'repositories')}
      </p>
      <Listed
        list={props.data.repositories}
        narrowed={props.data.q !== '' || props.data.show !== 'all'}
        thing="repository"
        q={props.data.q}
        none={<p class="sheet panel">There are no repositories that you may see.</p>}
      >
        <RepositoryRows items={props.data.repositories.items} />
      </Listed>
    </>
  );
}

const ACCOUNT_SORTS = [
  { value: 'name', words: 'Name' },
  { value: 'newest', words: 'Newest' },
];

function Accounts(props: { data: AccountsData }) {
  const isPeople = () => props.data.section === 'users';
  return (
    <>
      <div class="list-tools">
        <SearchList
          label={isPeople() ? 'Find a person or agent' : 'Find an organisation'}
          q={props.data.q}
        />
        <Show when={isPeople()}>
          <Pick
            label="Show"
            name="show"
            value={props.data.show}
            options={[
              { value: 'all', words: 'All' },
              { value: 'people', words: 'People' },
              { value: 'agents', words: 'Agents' },
            ]}
          />
        </Show>
        <Pick label="Sort by" name="sort" value={props.data.sort} options={ACCOUNT_SORTS} />
      </div>
      <p class="list-count muted num">
        {isPeople()
          ? counted(props.data.accounts.total, 'account', 'accounts')
          : counted(props.data.accounts.total, 'organisation', 'organisations')}
      </p>
      <Listed
        list={props.data.accounts}
        narrowed={props.data.q !== '' || props.data.show !== 'all'}
        thing={isPeople() ? 'account' : 'organisation'}
        q={props.data.q}
        none={<p class="sheet panel">There are no organisations that you may see.</p>}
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
              {props.account.agent_of ? `Agent of ${props.account.agent_of}` : 'Agent'}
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
          <p class="entry-about" dir="auto">
            {props.account.description}
          </p>
        </Show>
      </div>
    </li>
  );
}
