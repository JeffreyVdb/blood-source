import { useLocation } from '@solidjs/router';
import { Show } from 'solid-js';
import * as t from '#texts/issues';
import type { IssuesData } from '../../api/shapes-issues';
import { useActions } from '../../app/actions';
import { repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { withQuery } from '../../app/query';
import { usePage } from '../../app/use-page';
import { Empty } from '../../design/Empty';
import { Icon } from '../../design/Icon';
import { Pages } from '../../design/Pages';
import { RowsShape } from '../../design/Shape';
import { SearchList } from '../explore/ListTools';
import { Chosen, Filters, NARROWS, type Having } from './Filters';
import { IssueRows, StateLinks } from './IssueRows';
import './issues.css';

/** `/{owner}/{repo}/issues`. Everything that is chosen here is in the address. */
export default function IssuesPage() {
  const page = usePage<IssuesData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.title} />}>
      {(data) => <Issues data={data()} />}
    </Answered>
  );
}

function Issues(props: { data: IssuesData }) {
  const location = useLocation();
  const home = () => repoAddress(props.data.repo);
  const filter = () => props.data.filter;
  const isNarrowed = () => {
    const query = new URLSearchParams(location.search);
    return NARROWS.some((name) => query.get(name));
  };
  const isNew = () =>
    props.data.open + props.data.closed === 0 && !isNarrowed() && props.data.deleted === 0;
  const all = () =>
    withQuery(location, Object.fromEntries([...NARROWS, 'page'].map((name) => [name, undefined])));
  const having: Having = (changes) => withQuery(location, { ...changes, page: undefined });

  /** What is pinned stands above the list already. */
  const rest = () => {
    const pinned = props.data.pinned.map(({ number }) => number);
    return props.data.list.items.filter(({ number }) => !pinned.includes(number));
  };
  useActions(() => [
    ...(props.data.may.open
      ? [
          {
            words: t.newIssue,
            group: `${props.data.repo.owner}/${props.data.repo.name}`,
            icon: 'plus' as const,
            keys: 'n',
            to: `${home()}/issues/new`,
          },
        ]
      : []),
    {
      words: t.labels,
      group: `${props.data.repo.owner}/${props.data.repo.name}`,
      icon: 'tag',
      to: `${home()}/labels`,
    },
    {
      words: t.milestones,
      group: `${props.data.repo.owner}/${props.data.repo.name}`,
      icon: 'milestone',
      to: `${home()}/milestones`,
    },
  ]);

  return (
    <Page title={t.title} heading="hidden">
      <Show when={!isNew()} fallback={<NoIssues data={props.data} />}>
        <div class="list-tools">
          <SearchList label={t.find} q={filter().q} />
          <NewIssue data={props.data} />
        </div>
        <div class="issue-tools">
          <StateLinks state={filter().state} open={props.data.open} closed={props.data.closed} />
          <Filters data={props.data} having={having} />
        </div>
        <Chosen filter={filter()} having={having} all={all()} />
        <Show when={props.data.pinned.length > 0}>
          <section class="pinned" aria-labelledby="pinned">
            <h2 class="title" id="pinned">
              {t.pinned}
            </h2>
            <IssueRows
              items={props.data.pinned}
              toLabel={(id) => `${home()}/issues?labels=${id}`}
            />
          </section>
        </Show>
        <Show
          when={rest().length > 0}
          fallback={
            <Show
              when={isNarrowed() || props.data.list.page > 1}
              fallback={
                <Show when={props.data.pinned.length === 0}>
                  <p class="sheet panel">
                    {filter().state === 'closed' ? t.noneClosed : t.noneOpen}
                  </p>
                </Show>
              }
            >
              <div class="sheet panel nothing-fits">
                <p>{t.nothingFits}</p>
                <a href={all()}>{t.showAll}</a>
              </div>
            </Show>
          }
        >
          <IssueRows
            items={rest()}
            label={t.title}
            toLabel={(id) => having({ labels: String(id) })}
          />
        </Show>
        <Pages page={props.data.list.page} more={props.data.list.more} label={t.pages} />
        <Show when={props.data.deleted > 0}>
          <p>
            <a class="count-link" href={`${home()}/issues/deleted`}>
              <Icon name="bin" />
              {t.deletedCount({ count: props.data.deleted })}
            </a>
          </p>
        </Show>
      </Show>
    </Page>
  );
}

function NewIssue(props: { data: IssuesData }) {
  const home = () => repoAddress(props.data.repo);
  return (
    <div class="issue-links">
      <a class="count-link" href={`${home()}/labels`}>
        <Icon name="tag" />
        {t.labels}
      </a>
      <a class="count-link" href={`${home()}/milestones`}>
        <Icon name="milestone" />
        {t.milestones}
      </a>
      <Show when={props.data.may.open}>
        <a class="button" href={`${home()}/issues/new`}>
          <Icon name="plus" />
          {t.newIssue}
        </a>
      </Show>
    </div>
  );
}

function NoIssues(props: { data: IssuesData }) {
  const home = () => repoAddress(props.data.repo);
  return (
    <>
      <Empty title={t.noIssues}>
        <p class="prose">{t.noIssuesAbout}</p>
        <Show when={props.data.may.open}>
          <a class="button" href={`${home()}/issues/new`}>
            <Icon name="plus" />
            {t.newIssue}
          </a>
        </Show>
      </Empty>
      {/* Below, because the drawing in the box leaves no quiet place for more words. */}
      <Show when={props.data.may.manage}>
        <p>
          {t.prepare({
            labels: (words) => <a href={`${home()}/labels`}>{words}</a>,
            milestones: (words) => <a href={`${home()}/milestones`}>{words}</a>,
          })}
        </p>
      </Show>
    </>
  );
}
