import { useLocation } from '@solidjs/router';
import { Show } from 'solid-js';
import * as t from '#texts/issues';
import type { AllIssuesData } from '../../api/shapes-issues';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { withQuery } from '../../app/query';
import { usePage } from '../../app/use-page';
import { Pages } from '../../design/Pages';
import { RowsShape } from '../../design/Shape';
import { Tabs } from '../../design/Tabs';
import { SearchList } from '../explore/ListTools';
import { Pick } from '../explore/Pick';
import { IssueRows } from './IssueRows';
import { sortsFor, StateLinks } from './ListParts';
import './issues.css';

const KINDS = [
  { type: 'assigned', words: t.assignedToYou, none: t.noneAssigned },
  { type: 'created_by', words: t.openedByYou, none: t.noneOpened },
  { type: 'mentioned', words: t.mentioningYou, none: t.noneMentioning },
] as const;

/** `/issues`: those of all repositories that are about whoever is signed in. */
export default function AllIssuesPage() {
  const page = usePage<AllIssuesData>();
  const location = useLocation();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.yourIssues} />}>
      {(data) => (
        <Page title={t.yourIssues}>
          <Tabs
            label={t.yourIssues}
            tabs={KINDS.map(({ type, words }, place) => ({
              words,
              to: withQuery(location, { type: place ? type : undefined, page: undefined }),
              current: data().type === type,
            }))}
          />
          <div class="issue-tools">
            <StateLinks state={data().state} open={data().open} closed={data().closed} />
            <SearchList label={t.find} q={data().q} />
            <Pick label={t.sortBy} name="sort" value={data().sort} options={sortsFor(data().q)} />
          </div>
          <Show
            when={data().list.items.length > 0}
            fallback={
              <Show
                when={data().q || data().list.page > 1}
                fallback={
                  <p class="sheet panel">
                    {data().state === 'closed'
                      ? t.noneClosed
                      : KINDS.find(({ type }) => type === data().type)?.none}
                  </p>
                }
              >
                <div class="sheet panel nothing-fits">
                  <p>{t.nothingFits}</p>
                  <a href={withQuery(location, { q: undefined, page: undefined })}>{t.showAll}</a>
                </div>
              </Show>
            }
          >
            <IssueRows items={data().list.items} label={t.yourIssues} everywhere />
          </Show>
          <Pages page={data().list.page} more={data().list.more} label={t.pages} />
        </Page>
      )}
    </Answered>
  );
}
