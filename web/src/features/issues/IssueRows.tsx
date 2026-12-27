import type { JSX } from '@solidjs/web';
import { For, Show } from 'solid-js';
import * as d from '#texts/discussion';
import * as t from '#texts/issues';
import type { IssueLine } from '../../api/shapes-issues';
import { repoAddress } from '../../app/addresses';
import { number } from '../../app/language';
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
