import type { JSX } from '@solidjs/web';
import { For, Show } from 'solid-js';
import * as d from '#texts/discussion';
import * as t from '#texts/issues';
import * as m from '#texts/merges';
import type { Repo, Someone } from '../../api/shapes';
import type { IssueFilter } from '../../api/shapes-issues';
import { useSession } from '../../app/session';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { nameOf } from '../discussion/AvatarRow';
import { Chooser, type Option } from '../discussion/Chooser';
import { labelOption, milestoneOption, optionsOf, personOption } from '../discussion/choices';
import { LabelColor } from '../discussion/LabelChip';
import { Pick } from '../explore/Pick';
import { sortsFor } from './IssueRows';

/** What narrows a list of issues or merge requests down, by its name in the address. */
export const NARROWS = ['q', 'labels', 'milestone', 'assignee', 'author', 'mentions', 'asked'];
const NOTHING = '0';

export type Having = (changes: Record<string, string | undefined>) => string;

/** A list for each thing that an issue can have. Every choice is a link to the list with it. */
export function Filters(props: {
  data: { repo: Repo; filter: IssueFilter };
  having: Having;
  /** What the list is of. The people and milestones to choose from belong to it. */
  of?: 'issues' | 'pulls';
}) {
  const of = () => props.of ?? 'issues';
  const options: typeof optionsOf = (repo, kind, toOption, chosen, only) =>
    optionsOf(repo, kind, toOption, chosen, only, of());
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
  const about = (what: 'assignee' | 'author' | 'mentions' | 'asked') =>
    props.having({
      assignee: undefined,
      author: undefined,
      mentions: undefined,
      asked: undefined,
      [what]: me(),
    });

  const loadLabels = async () => {
    const all = await options(repo(), 'labels', labelOption, filter().labels);
    return all.length > 0 ? [nothing(t.withoutLabels), ...all] : [];
  };
  const loadMilestones = async () => {
    const all = await options(repo(), 'milestones', milestoneOption);
    return all.length > 0 ? [nothing(t.withoutMilestone), ...all] : [];
  };
  const loadAssignees = async () => {
    const all = await options(repo(), 'assignees', personOption);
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
          none={of() === 'pulls' ? m.noAssignees : t.noAssignees}
        />
        <Chooser
          label={t.filterAuthor}
          class={style(author.length > 0)}
          button={button(t.author, author.length > 0)}
          chosen={author}
          load={() => options(repo(), 'authors', personOption)}
          to={only('author', author)}
          none={of() === 'pulls' ? m.noAuthors : t.noAuthors}
        />
      </>
    );
  };
  return (
    <div class="issue-filters" role="group" aria-label={t.filters}>
      {lists()}
      <Show when={me()}>
        <Menu button={button(t.yours, false)}>
          <a href={about('assignee')}>{t.assignedToYou}</a>
          <a href={about('author')}>{t.openedByYou}</a>
          <a href={about('mentions')}>{t.mentioningYou}</a>
          <Show when={of() === 'pulls'}>
            <a href={about('asked')}>{m.waitingForYou}</a>
          </Show>
        </Menu>
      </Show>
      <Pick label={t.sortBy} name="sort" value={filter().sort} options={sortsFor(filter().q)} />
    </div>
  );
}

/** What the list is narrowed to, each with the way to take it back. */
export function Chosen(props: {
  filter: IssueFilter;
  /** Whose review is asked for, in a list of merge requests. */
  asked?: Someone | null;
  having: Having;
  all: string;
}) {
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
    if (props.asked) one('asked', m.waitingFor({ person: nameOf(props.asked) }));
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
