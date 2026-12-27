import { useLocation } from '@solidjs/router';
import type { JSX } from '@solidjs/web';
import { For, Show } from 'solid-js';
import * as d from '#texts/discussion';
import * as t from '#texts/issues';
import type { IssueLine } from '../../api/shapes-issues';
import { repoAddress } from '../../app/addresses';
import { number } from '../../app/language';
import { withQuery } from '../../app/query';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { AvatarRow, nameOf } from '../discussion/AvatarRow';
import { LabelChips } from '../discussion/LabelChip';
import { DueDate, StateIcon } from '../discussion/State';
import './issues.css';

export const issueAddress = (issue: Pick<IssueLine, 'owner' | 'repository' | 'number' | 'merge'>) =>
  `${repoAddress({ owner: issue.owner, name: issue.repository })}/${issue.merge ? 'pulls' : 'issues'}/${issue.number}`;

/** Issues or merge requests below each other. */
export function IssueRows<T extends IssueLine>(props: {
  items: T[];
  /** More about each, at the end of its second line. */
  about?: (issue: T) => JSX.Element;
  /** Says in which repository each is, for lists over several. */
  everywhere?: boolean;
  /** Where the labels lead, in the list of one repository. */
  toLabel?: (id: number) => string;
  label?: string;
}) {
  return (
    <ul class="rows sheet entries issue-rows" aria-label={props.label}>
      <For
        each={props.items}
        keyed={(issue) => `${issue.owner}/${issue.repository}/${issue.number}`}
      >
        {(issue) => (
          <li>
            <StateIcon of={issue()} />
            <div class="entry">
              <p class="entry-name">
                <a href={issueAddress(issue())} dir="auto">
                  {issue().title}
                </a>
                <LabelChips
                  labels={issue().labels}
                  to={
                    props.toLabel &&
                    ((label) => props.toLabel!((label as IssueLine['labels'][number]).id))
                  }
                />
              </p>
              <p class="issue-about">
                <span class="num">
                  <Show when={props.everywhere}>
                    {issue().owner}/{issue().repository}
                  </Show>
                  #{issue().number}
                </span>
                <span>
                  {(issue().state === 'open' ? t.openedBy : t.closedAgo)({
                    time: () => <Time at={issue().closed_at ?? issue().created_at} />,
                    person: () => <span dir="auto">{nameOf(issue().author)}</span>,
                  })}
                </span>
                <Show when={issue().milestone}>
                  {(milestone) => (
                    <span class="issue-milestone">
                      <Icon name="milestone" />
                      <span dir="auto">{milestone().title}</span>
                    </span>
                  )}
                </Show>
                <Show when={issue().due_at}>
                  {(due) => <DueDate at={due()} open={issue().state === 'open'} />}
                </Show>
                {props.about?.(issue())}
              </p>
            </div>
            <span class="end issue-end">
              <AvatarRow people={issue().assignees} words={(names) => d.assignedTo({ names })} />
              <Show when={issue().comments > 0}>
                <a
                  class="issue-comments num"
                  href={issueAddress(issue())}
                  aria-label={d.comments({ count: issue().comments })}
                  title={d.comments({ count: issue().comments })}
                  tabindex="-1"
                >
                  <Icon name="comment" />
                  {number(issue().comments)}
                </a>
              </Show>
            </span>
          </li>
        )}
      </For>
    </ul>
  );
}

/** Open or closed ones, each with how many there are. */
export function StateLinks(props: {
  state: string;
  open: number;
  closed: number;
  label?: string;
  /** They are merge requests. */
  merge?: boolean;
}) {
  const location = useLocation();
  const to = (state?: string) => withQuery(location, { state, page: undefined });
  return (
    <nav class="segments state-links" aria-label={props.label ?? t.state}>
      <a href={to()} aria-current={props.state === 'open' ? 'true' : undefined}>
        <Icon name={props.merge ? 'pull' : 'issue'} />
        {t.open} <span class="num">{number(props.open)}</span>
      </a>
      <a href={to('closed')} aria-current={props.state === 'closed' ? 'true' : undefined}>
        <Icon name="check" />
        {t.closed} <span class="num">{number(props.closed)}</span>
      </a>
    </nav>
  );
}

const SORTS = [
  { value: 'latest', words: t.newest },
  { value: 'oldest', words: t.oldest },
  { value: 'recentupdate', words: t.recentlyChanged },
  { value: 'leastupdate', words: t.longUnchanged },
  { value: 'mostcomment', words: t.mostComments },
  { value: 'leastcomment', words: t.fewestComments },
  { value: 'nearduedate', words: t.dueSoon },
  { value: 'farduedate', words: t.dueLate },
];
/** What fits the words best comes first in a search, unless somebody wants it otherwise. */
export const sortsFor = (q: string) =>
  q ? [{ value: 'relevance', words: t.bestFit }, ...SORTS] : SORTS;
