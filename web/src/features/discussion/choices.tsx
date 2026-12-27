import * as d from '#texts/discussion';
import type { Repo, Someone } from '../../api/shapes';
import type { IssueChoices, LabelLine, MilestoneLine } from '../../api/shapes-issues';
import { Avatar } from '../../design/Avatar';
import { getChoices } from './api';
import { nameOf } from './AvatarRow';
import type { Option } from './Chooser';
import { LabelChip } from './LabelChip';
import { dayOf } from './State';

/** What the lists of labels, people and milestones have in them. */

/** `priority` of `priority/high`, when only one of them can be on an issue. */
const scopeOf = ({ exclusive, name }: LabelLine) => {
  const at = name.lastIndexOf('/');
  return exclusive && at > 0 ? name.slice(0, at) : undefined;
};

export const labelOption = (label: LabelLine): Option => ({
  key: String(label.id),
  words: label.name,
  about: label.description,
  group: scopeOf(label),
  look: <LabelChip label={{ name: label.name, color: label.color }} />,
});

export const milestoneOption = (milestone: MilestoneLine): Option => ({
  key: String(milestone.id),
  words: milestone.title,
  about: milestone.closed_at
    ? d.closed
    : milestone.due_at
      ? d.due({ day: dayOf(milestone.due_at) })
      : undefined,
});

export const personOption = (person: Someone): Option => ({
  key: person.account ?? '',
  words: `${person.name} ${person.account ?? ''}`,
  look: (
    <span class="person">
      <Avatar account={person.account ?? ''} name={person.name} agent={person.agent} />
      <strong class="cut">{person.account}</strong>
      <span class="cut muted small" dir="auto">
        {person.name === person.account ? '' : nameOf(person)}
      </span>
    </span>
  ),
});

/**
 * The options of a list, with those that are chosen already: an archived label can still be on an
 * issue, and somebody who left can still be assigned.
 */
export async function optionsOf<
  K extends 'labels' | 'milestones' | 'authors' | 'assignees' | 'writers',
>(
  repo: Repo,
  kind: K,
  toOption: (one: IssueChoices[K][number]) => Option,
  chosen: IssueChoices[K][number][] = [],
  only: (one: IssueChoices[K][number]) => boolean = () => true,
  of: 'issues' | 'pulls' = 'issues',
): Promise<Option[]> {
  const all = (await getChoices(repo, of))[kind] as IssueChoices[K][number][];
  const options = [...chosen, ...all.filter(only)].map(toOption);
  return [...new Map(options.map((one) => [one.key, one])).values()];
}
