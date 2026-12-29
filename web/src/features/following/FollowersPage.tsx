import { For } from 'solid-js';
import * as t from '#texts/followers';
import type { FollowersData } from '../../api/shapes-people';
import { Answered } from '../../app/Answered';
import { repoAddress } from '../../app/addresses';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Pages } from '../../design/Pages';
import { RowsShape } from '../../design/Shape';
import { AccountRow } from '../explore/AccountRow';

/** `/{owner}/{repo}/stars` and `/watchers`: who gave a repository a star, or hears of all in it. */
export default function FollowersPage() {
  const page = usePage<FollowersData>();
  return (
    <Answered page={page()} waiting={<RowsShape />}>
      {(data) => <Followers data={data()} />}
    </Answered>
  );
}

function Followers(props: { data: FollowersData }) {
  const isStars = () => props.data.page === 'stars';
  const accounts = () => props.data.accounts;
  const link = (page: FollowersData['page'], words: string) => (
    <a
      href={`${repoAddress(props.data.repo)}/${page}`}
      aria-current={props.data.page === page ? 'true' : undefined}
    >
      {words}
    </a>
  );
  return (
    <Page title={isStars() ? t.stars : t.watchers}>
      <div class="list-tools">
        <nav class="segments" aria-label={t.lists}>
          {link('stars', t.stars)}
          {link('watchers', t.watchers)}
        </nav>
      </div>
      {accounts().items.length === 0 ? (
        <p class="sheet panel">{isStars() ? t.noStars : t.noWatchers}</p>
      ) : (
        <>
          <p>{(isStars() ? t.starCount : t.watcherCount)({ count: accounts().total })}</p>
          <ul class="rows sheet entries">
            <For each={accounts().items} keyed={(account) => account.name}>
              {(account) => <AccountRow account={account()} />}
            </For>
          </ul>
        </>
      )}
      <Pages page={accounts().page} more={accounts().more} label={t.pages} />
      <p class="small muted">{t.privateOnes}</p>
    </Page>
  );
}
