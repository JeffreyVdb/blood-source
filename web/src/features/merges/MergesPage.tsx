import { useLocation } from '@solidjs/router';
import { Show } from 'solid-js';
import * as i from '#texts/issues';
import * as t from '#texts/merges';
import type { MergesData } from '../../api/shapes-merges';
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
import { Chosen, Filters, NARROWS, type Having } from '../issues/Filters';
import { IssueRows } from '../issues/IssueRows';
import { StateLinks } from '../issues/ListParts';
import { headName, newMergeAddress } from './addresses';
import { Glance, Way } from './Glance';
import './merges.css';

/** `/{owner}/{repo}/pulls`. Everything that is chosen here is in the address. */
export default function MergesPage() {
  const page = usePage<MergesData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.title} />}>
      {(data) => <Merges data={data()} />}
    </Answered>
  );
}

function Merges(props: { data: MergesData }) {
  const location = useLocation();
  const repo = () => props.data.repo;
  const home = () => repoAddress(repo());
  const isNarrowed = () => {
    const query = new URLSearchParams(location.search);
    return NARROWS.some((name) => query.get(name));
  };
  const isNew = () => props.data.open + props.data.closed === 0 && !isNarrowed();
  const all = () =>
    withQuery(location, Object.fromEntries([...NARROWS, 'page'].map((name) => [name, undefined])));
  const having: Having = (changes) => withQuery(location, { ...changes, page: undefined });

  useActions(() => {
    if (!props.data.may.open || repo().empty) return [];
    const group = `${repo().owner}/${repo().name}`;
    return [{ words: t.newMerge, group, icon: 'plus', keys: 'n', to: newMergeAddress(repo()) }];
  });

  return (
    <Page title={t.title} heading="hidden">
      <Show when={!isNew()} fallback={<NoMerges data={props.data} />}>
        <div class="list-tools">
          <SearchList label={t.find} q={props.data.filter.q} />
          <div class="issue-links">
            <NewMerge data={props.data} />
          </div>
        </div>
        <div class="issue-tools">
          <StateLinks
            state={props.data.filter.state}
            open={props.data.open}
            closed={props.data.closed}
            merge
          />
          <Filters data={props.data} having={having} of="pulls" />
        </div>
        <Chosen filter={props.data.filter} asked={props.data.asked} having={having} all={all()} />
        <Show
          when={props.data.list.items.length > 0}
          fallback={
            <Show
              when={isNarrowed() || props.data.list.page > 1}
              fallback={
                <p class="sheet panel">
                  {props.data.filter.state === 'closed' ? t.noneClosed : t.noneOpen}
                </p>
              }
            >
              <div class="sheet panel nothing-fits">
                <p>{t.nothingFits}</p>
                <a href={all()}>{i.showAll}</a>
              </div>
            </Show>
          }
        >
          <IssueRows
            items={props.data.list.items}
            label={t.title}
            toLabel={(id) => having({ labels: String(id) })}
            about={(merge) => (
              <>
                <Way from={headName(repo(), merge.head)} into={merge.base} />
                <Glance of={merge} />
              </>
            )}
          />
        </Show>
        <Pages page={props.data.list.page} more={props.data.list.more} label={t.pages} />
        <p class="issue-links merge-links">
          <a class="count-link" href={`${home()}/labels`}>
            <Icon name="tag" />
            {i.labels}
          </a>
          <a class="count-link" href={`${home()}/milestones`}>
            <Icon name="milestone" />
            {i.milestones}
          </a>
        </p>
      </Show>
    </Page>
  );
}

function NewMerge(props: { data: MergesData }) {
  return (
    <Show when={props.data.may.open && !props.data.repo.empty}>
      <a class="button" href={newMergeAddress(props.data.repo)}>
        <Icon name="plus" />
        {t.newMerge}
      </a>
    </Show>
  );
}

function NoMerges(props: { data: MergesData }) {
  return (
    <Empty title={t.none}>
      <p class="prose">{props.data.repo.empty ? t.noneInEmpty : t.noneAbout}</p>
      <NewMerge data={props.data} />
    </Empty>
  );
}
