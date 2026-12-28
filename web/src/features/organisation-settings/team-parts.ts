import * as t from '#texts/teams';
import type { Rights } from '../../api/shapes-people';

export type Part = keyof Rights;

/** Each part of a repository that can have a right of its own, and what the API calls it. */
export const PARTS: { part: Part; words: string; unit: string }[] = [
  { part: 'code', words: t.code, unit: 'repo.code' },
  { part: 'issues', words: t.issues, unit: 'repo.issues' },
  { part: 'merge_requests', words: t.mergeRequests, unit: 'repo.pulls' },
  { part: 'projects', words: t.projects, unit: 'repo.projects' },
  { part: 'actions', words: t.actions, unit: 'repo.actions' },
  { part: 'releases', words: t.releases, unit: 'repo.releases' },
  { part: 'wiki', words: t.wiki, unit: 'repo.wiki' },
  { part: 'packages', words: t.packages, unit: 'repo.packages' },
];

/** What a team gives, in a line or two: what its members may write, and what they may only read. */
export function rightsInWords(rights: Rights): string[] {
  const those = (level: 'read' | 'write') =>
    PARTS.filter(({ part }) => rights[part] === level).map(({ words }) => words);
  const writes = those('write');
  const reads = those('read');
  if (writes.length + reads.length === 0) return [t.givesNothing];
  return [
    ...(writes.length > 0 ? [t.writes({ parts: writes.join(', ') })] : []),
    ...(reads.length > 0 ? [t.reads({ parts: reads.join(', ') })] : []),
  ];
}

/** `units_map` of the API, from the fields of the form. */
export const unitsFrom = (values: Record<string, string>) =>
  Object.fromEntries(PARTS.map(({ part, unit }) => [unit, values[`right-${part}`] ?? 'none']));
