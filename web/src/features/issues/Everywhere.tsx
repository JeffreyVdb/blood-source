import { useLocation } from '@solidjs/router';
import type { JSX } from '@solidjs/web';
import { Show } from 'solid-js';
import * as t from '#texts/issues';
import type { AllIssuesData, IssueLine } from '../../api/shapes-issues';
import { Page } from '../../app/Page';
import { withQuery } from '../../app/query';
import { Pages } from '../../design/Pages';
import { Tabs } from '../../design/Tabs';
import { SearchList } from '../explore/ListTools';
import { Pick } from '../explore/Pick';
import { IssueRows, sortsFor, StateLinks } from './IssueRows';

/** What the list says, for issues or for merge requests. */
export interface EverywhereWords {
  title: string;
  find: string;
  pages: string;
  noneClosed: string;
  nothingFits: string;
}

interface Data<T extends IssueLine> extends Omit<AllIssuesData, 'list'> {
  list: { items: T[]; page: number; more: boolean };
}

/** Issues or merge requests of all repositories that have to do with whoever is signed in. */
export function Everywhere<T extends IssueLine>(props: {
  data: Data<T>;
  words: EverywhereWords;
  /** Each is a tab. The first one is what the address without a `type` shows. */
  kinds: readonly { type: string; words: string; none: string }[];
  merge?: boolean;
  about?: (one: T) => JSX.Element;
}) {
  const location = useLocation();
  return (
    <Page title={props.words.title}>
      <Tabs
        label={props.words.title}
        tabs={props.kinds.map(({ type, words }, place) => ({
          words,
          to: withQuery(location, { type: place ? type : undefined, page: undefined }),
          current: props.data.type === type,
        }))}
      />
      <div class="issue-tools">
        <StateLinks
          state={props.data.state}
          open={props.data.open}
          closed={props.data.closed}
          merge={props.merge}
        />
        <SearchList label={props.words.find} q={props.data.q} />
        <Pick
          label={t.sortBy}
          name="sort"
          value={props.data.sort}
          options={sortsFor(props.data.q)}
        />
      </div>
      <Show
        when={props.data.list.items.length > 0}
        fallback={
          <Show
            when={props.data.q || props.data.list.page > 1}
            fallback={
              <p class="sheet panel">
                {props.data.state === 'closed'
                  ? props.words.noneClosed
                  : props.kinds.find(({ type }) => type === props.data.type)?.none}
              </p>
            }
          >
            <div class="sheet panel nothing-fits">
              <p>{props.words.nothingFits}</p>
              <a href={withQuery(location, { q: undefined, page: undefined })}>{t.showAll}</a>
            </div>
          </Show>
        }
      >
        <IssueRows
          items={props.data.list.items}
          label={props.words.title}
          about={props.about}
          everywhere
        />
      </Show>
      <Pages page={props.data.list.page} more={props.data.list.more} label={props.words.pages} />
    </Page>
  );
}
