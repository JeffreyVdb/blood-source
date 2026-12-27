import { useLocation } from '@solidjs/router';
import type { JSX } from '@solidjs/web';
import { For, Show } from 'solid-js';
import * as d from '#texts/discussion';
import * as t from '#texts/issues';
import type { IssueFilter, IssuesData } from '../../api/shapes-issues';
import { useActions } from '../../app/actions';
import { repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { withQuery } from '../../app/query';
import { useSession } from '../../app/session';
import { usePage } from '../../app/use-page';
import { Empty } from '../../design/Empty';
import { Icon } from '../../design/Icon';
import { Pages } from '../../design/Pages';
import { RowsShape } from '../../design/Shape';
import { nameOf } from '../discussion/AvatarRow';
import { Chooser, type Option } from '../discussion/Chooser';
import { labelOption, milestoneOption, optionsOf, personOption } from '../discussion/choices';
import { LabelColor } from '../discussion/LabelChip';
import { Menu } from '../../design/Menu';
import { SearchList } from '../explore/ListTools';
import { Pick } from '../explore/Pick';
import { IssueRows, sortsFor, StateLinks } from './IssueRows';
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

/** What narrows the list down, by its name in the address. */
const NARROWS = ['q', 'labels', 'milestone', 'assignee', 'author', 'mentions'];
const NOTHING = '0';

function Issues(props: { data: IssuesData }) {
  const location = useLocation();
  const { session } = useSession();
  const home = () => repoAddress(props.data.repo);
  const filter = () => props.data.filter;
  const me = () => session().person?.name;
  const isNarrowed = () => {
    const query = new URLSearchParams(location.search);
    return NARROWS.some((name) => query.get(name));
  };
  const isNew = () =>
    props.data.open + props.data.closed === 0 && !isNarrowed() && props.data.deleted === 0;
  const all = () =>
    withQuery(location, Object.fromEntries([...NARROWS, 'page'].map((name) => [name, undefined])));
  const having = (changes: Record<string, string | undefined>) =>
    withQuery(location, { ...changes, page: undefined });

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
        <Chosen filter={filter()} having={having} all={all()} me={me()} />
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

type Having = (changes: Record<string, string | undefined>) => string;

/** A list for each thing that an issue can have. Every choice is a link to the list with it. */
function Filters(props: { data: IssuesData; having: Having }) {
  const { session } = useSession();
  const repo = () => props.data.repo;
  const filter = () => props.data.filter;
  const without = (what: 'labels' | 'milestone' | 'assignee') => filter().without.includes(what);
  const labels = () =>
    without('labels') ? [NOTHING] : filter().labels.map(({ id }) => String(id));
  const one = (id: string | number | null | undefined, isNothing = false) =>
    isNothing ? [NOTHING] : id == null ? [] : [String(id)];
  /** The same choice again takes it away. */
  const only = (name: string, chosen: string[]) => (key: string) =>
    props.having({ [name]: chosen.includes(key) ? undefined : key });
  const nothing = (words: string): Option => ({ key: NOTHING, words, first: true });
  const button = (words: string, isOn: boolean): JSX.Element => (
    <>
      {words}
      <Show when={isOn}>
        <span class="sr">{t.filterIsOn}</span>
      </Show>
      <Icon name="down" />
    </>
  );
  const style = (isOn: boolean) => (isOn ? 'button quiet on' : 'button quiet');
  const me = () => session().person?.name;

  const loadLabels = async () => {
    const all = await optionsOf(repo(), 'labels', labelOption, filter().labels);
    return all.length > 0 ? [nothing(t.withoutLabels), ...all] : [];
  };
  const loadMilestones = async () => {
    const all = await optionsOf(repo(), 'milestones', milestoneOption);
    return all.length > 0 ? [nothing(t.withoutMilestone), ...all] : [];
  };
  const loadAssignees = async () => {
    const all = await optionsOf(repo(), 'assignees', personOption);
    return all.length > 0 ? [nothing(t.withoutAssignee), ...all] : [];
  };
  const lists = () => {
    const [milestone, assignee, author] = [
      one(filter().milestone?.id, without('milestone')),
      one(filter().assignee?.account, without('assignee')),
      one(filter().author?.account),
    ];
    return (
      <>
        <Chooser
          label={t.filterLabels}
          class={style(labels().length > 0)}
          button={button(t.label, labels().length > 0)}
          chosen={labels()}
          many
          load={loadLabels}
          to={(key) => {
            if (key === NOTHING) return only('labels', labels())(key);
            const now = labels().filter((id) => id !== NOTHING);
            const next = now.includes(key) ? now.filter((id) => id !== key) : [...now, key];
            return props.having({ labels: next.join(',') });
          }}
          none={t.noLabels}
        />
        <Chooser
          label={t.filterMilestone}
          class={style(milestone.length > 0)}
          button={button(t.milestone, milestone.length > 0)}
          chosen={milestone}
          load={loadMilestones}
          to={only('milestone', milestone)}
          none={t.noMilestones}
        />
        <Chooser
          label={t.filterAssignee}
          class={style(assignee.length > 0)}
          button={button(t.assignee, assignee.length > 0)}
          chosen={assignee}
          load={loadAssignees}
          to={only('assignee', assignee)}
          none={t.noAssignees}
        />
        <Chooser
          label={t.filterAuthor}
          class={style(author.length > 0)}
          button={button(t.author, author.length > 0)}
          chosen={author}
          load={() => optionsOf(repo(), 'authors', personOption)}
          to={only('author', author)}
          none={t.noAuthors}
        />
      </>
    );
  };
  return (
    <div class="issue-filters" role="group" aria-label={t.filters}>
      {lists()}
      <Show when={me()}>
        {(me) => (
          <Menu button={button(t.yours, false)}>
            <a href={props.having({ assignee: me(), author: undefined, mentions: undefined })}>
              {t.assignedToYou}
            </a>
            <a href={props.having({ author: me(), assignee: undefined, mentions: undefined })}>
              {t.openedByYou}
            </a>
            <a href={props.having({ mentions: me(), author: undefined, assignee: undefined })}>
              {t.mentioningYou}
            </a>
          </Menu>
        )}
      </Show>
      <Pick label={t.sortBy} name="sort" value={filter().sort} options={sortsFor(filter().q)} />
    </div>
  );
}

/** What the list is narrowed to, each with the way to take it back. */
function Chosen(props: { filter: IssueFilter; having: Having; all: string; me?: string }) {
  const parts = () => {
    const { labels, milestone, assignee, author, mentions, without, unknown } = props.filter;
    const all: { key: string; words: string; color?: string; to: string }[] = [];
    for (const label of labels) {
      const others = labels.filter(({ id }) => id !== label.id).map(({ id }) => id);
      all.push({
        key: `label-${label.id}`,
        words: label.name,
        color: label.color,
        to: props.having({ labels: others.join(',') }),
      });
    }
    const one = (name: string, words: string) =>
      all.push({ key: name, words, to: props.having({ [name]: undefined }) });
    if (without.includes('labels')) one('labels', t.withoutLabels);
    if (without.includes('milestone')) one('milestone', t.withoutMilestone);
    if (without.includes('assignee')) one('assignee', t.withoutAssignee);
    if (milestone) one('milestone', t.inMilestone({ milestone: milestone.title }));
    if (assignee) one('assignee', d.assignedTo({ names: nameOf(assignee) }));
    if (author) one('author', t.byAuthor({ person: nameOf(author) }));
    if (mentions) one('mentions', t.mentions({ person: nameOf(mentions) }));
    return { all, unknown };
  };
  return (
    <Show when={parts().all.length > 0 || parts().unknown.length > 0}>
      <div class="chosen">
        <ul class="chips" aria-label={t.chosen}>
          <For each={parts().all} keyed={(one) => one.key}>
            {(one) => (
              <li>
                <a class="chip" href={one().to} aria-label={t.remove({ filter: one().words })}>
                  <Show when={one().color}>{(color) => <LabelColor color={color()} />}</Show>
                  <span dir="auto">{one().words}</span>
                  <Icon name="close" />
                </a>
              </li>
            )}
          </For>
        </ul>
        <a href={props.all}>{t.clearFilters}</a>
        <Show when={parts().unknown.length > 0}>
          <p class="error">
            <Icon name="issue" />
            {t.unknownNames({ names: parts().unknown.join(', ') })}
          </p>
        </Show>
      </div>
    </Show>
  );
}
