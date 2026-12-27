import type { Repo, Someone } from '../../api/shapes';
import { findAccounts, findIssues, type FoundIssue } from './api';
import type { Mention } from './editing';

/** Something that can be put in place of `@bo` or `#12`. */
export interface Suggestion {
  /** What it becomes. */
  put: string;
  person?: Someone;
  issue?: FoundIssue;
}

const MOST = 8;

/** Those who are here already come first, without a question to the server. */
export function peopleHere(people: Someone[], words: string): Suggestion[] {
  const start = words.toLowerCase();
  const fits = ({ account, name }: Someone) =>
    account?.toLowerCase().startsWith(start) ||
    name
      .toLowerCase()
      .split(/\s+/)
      .some((word) => word.startsWith(start));
  const seen = new Set<string>();
  return people
    .filter((one) => {
      if (!one.account || seen.has(one.account) || !fits(one)) return false;
      seen.add(one.account);
      return true;
    })
    .slice(0, MOST)
    .map((person) => ({ put: `@${person.account}`, person }));
}

/** What the server knows besides. */
export async function moreFor(
  mention: Mention,
  repo: Repo,
  here: Suggestion[],
  signal: AbortSignal,
): Promise<Suggestion[]> {
  if (mention.sign === '#') {
    const issues = await findIssues(repo, mention.words, signal);
    return issues.map((issue) => ({ put: `#${issue.number}`, issue }));
  }
  if (!mention.words) return here;
  const found = await findAccounts(mention.words, signal);
  const known = new Set(here.map(({ put }) => put));
  const more = found
    .filter(({ name }) => !known.has(`@${name}`))
    .map(({ name, full_name, agent_of }) => ({
      put: `@${name}`,
      person: { name: full_name || name, account: name, agent: agent_of !== null },
    }));
  return [...here, ...more].slice(0, MOST);
}
