import type { IssueChoices } from '../../api/shapes-issues';
import type { FactChange, FactsOf } from './Facts';

/** Labels, people and a milestone for something that is still being written. */

/** What was chosen last time, from a draft. */
export function parsed(text: string | undefined): FactsOf | undefined {
  try {
    const facts = JSON.parse(text ?? '') as FactsOf;
    return Array.isArray(facts.labels) && Array.isArray(facts.assignees) ? facts : undefined;
  } catch {
    return undefined;
  }
}

/** The same as the server does for an issue that is there, for one that is still being written. */
export async function withChange(
  now: FactsOf,
  change: FactChange,
  choices: () => Promise<IssueChoices>,
): Promise<FactsOf> {
  if ('due' in change) return { ...now, due_at: change.due && `${change.due}T23:59:59Z` };
  const { labels, writers, milestones } = await choices();
  if ('labels' in change)
    return {
      ...now,
      labels: [...now.labels, ...labels].filter(
        ({ id }, at, all) =>
          change.labels.includes(id) && all.findIndex((label) => label.id === id) === at,
      ),
    };
  if ('assignees' in change)
    return {
      ...now,
      assignees: writers.filter(({ account }) => account && change.assignees.includes(account)),
    };
  return { ...now, milestone: milestones.find(({ id }) => id === change.milestone) ?? null };
}
