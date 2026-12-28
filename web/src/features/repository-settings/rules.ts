import type { BranchRule } from '../../api/shapes-settings';

/** Who may do something: nobody, everybody who may write, or those in a list. */
export type Who = 'nobody' | 'writers' | 'listed';

/** What a rule can open to somebody, with the names that the API has for each. */
export const DOORS = {
  push: {
    on: 'enable_push',
    only: 'enable_push_whitelist',
    people: 'push_whitelist_usernames',
    teams: 'push_whitelist_teams',
    keys: 'push_whitelist_deploy_keys',
  },
  force: {
    on: 'enable_force_push',
    only: 'enable_force_push_allowlist',
    people: 'force_push_allowlist_usernames',
    teams: 'force_push_allowlist_teams',
    keys: 'force_push_allowlist_deploy_keys',
  },
  delete: {
    on: 'enable_deletion',
    only: 'enable_deletion_allowlist',
    people: 'deletion_allowlist_usernames',
    teams: 'deletion_allowlist_teams',
  },
  merge: {
    only: 'enable_merge_whitelist',
    people: 'merge_whitelist_usernames',
    teams: 'merge_whitelist_teams',
  },
  approve: {
    only: 'enable_approvals_whitelist',
    people: 'approvals_whitelist_username',
    teams: 'approvals_whitelist_teams',
  },
  /** Past the rule. Everybody at once cannot be allowed that, so there is no switch for it. */
  bypass: {
    on: 'enable_bypass_allowlist',
    people: 'bypass_allowlist_usernames',
    teams: 'bypass_allowlist_teams',
  },
} as const;
export type Door = keyof typeof DOORS;

interface Names {
  on?: keyof BranchRule;
  only?: keyof BranchRule;
  people: keyof BranchRule;
  teams: keyof BranchRule;
  /** Whether deploy keys can be listed too. */
  keys?: keyof BranchRule;
}
const namesOf = (door: Door): Names => DOORS[door];

export function whoOf(rule: BranchRule, door: Door): Who {
  const { on, only } = namesOf(door);
  if (on && !rule[on]) return 'nobody';
  return !only || rule[only] ? 'listed' : 'writers';
}

/** People by their names, and teams with this in front: no account can have it in its name. */
const TEAM = 'team:';
export const isTeam = (key: string) => key.startsWith(TEAM);
export const teamKey = (name: string) => TEAM + name;
export const nameOfKey = (key: string) => (isTeam(key) ? key.slice(TEAM.length) : key);

/** Whether deploy keys are listed. Nothing if they cannot be. */
export function keysIn(rule: BranchRule, door: Door): boolean | undefined {
  const { keys } = namesOf(door);
  return keys && Boolean(rule[keys]);
}

export function listedIn(rule: BranchRule, door: Door): string[] {
  const { people, teams } = namesOf(door);
  return [...(rule[people] as string[]), ...(rule[teams] as string[]).map(teamKey)];
}

/** The fields of the API for who may do something. A list that is not used stays as it is. */
export function doorBody(
  door: Door,
  who: Who,
  listed: string[],
  withKeys = false,
): Partial<BranchRule> {
  const { on, only, people, teams, keys } = namesOf(door);
  return {
    ...(on ? { [on]: who !== 'nobody' } : {}),
    ...(only && who !== 'nobody' ? { [only]: who === 'listed' } : {}),
    ...(who === 'listed'
      ? {
          [people]: listed.filter((key) => !isTeam(key)),
          [teams]: listed.filter(isTeam).map(nameOfKey),
          ...(keys ? { [keys]: withKeys } : {}),
        }
      : {}),
  };
}

/** One name in each line, without what is empty or there twice. */
export const linesOf = (text: string) => [
  ...new Set(
    text
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean),
  ),
];

/**
 * Whether the rule at `at` can go one place on. The server asks a rule for one branch before any
 * pattern, whatever their order is, so they never change places.
 */
export function canMove(names: string[], at: number, by: 1 | -1): boolean {
  const [one, other] = [names[at], names[at + by]];
  return one !== undefined && other !== undefined && one.includes('*') === other.includes('*');
}

/** The ids in their new order, with the one at `at` moved by one. */
export function moved(ids: number[], at: number, by: 1 | -1): number[] {
  const all = [...ids];
  const [one] = all.splice(at, 1);
  if (one !== undefined) all.splice(at + by, 0, one);
  return all;
}
