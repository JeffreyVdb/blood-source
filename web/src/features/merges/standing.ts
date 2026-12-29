import type { MergeData, Method, Obstacle } from '../../api/shapes-merges';

/** What keeps a merge request, or what became of it, in the order in which it matters. */
export type Standing =
  | 'merged'
  | 'closed'
  /** Somebody is merging it now. */
  | 'merging'
  | 'no-branch'
  | 'no-base'
  | 'draft'
  | 'conflict'
  | 'nothing'
  /** The server has not looked yet whether it fits. */
  | 'unknown'
  /** A rule or a check is against it. */
  | 'blocked'
  | 'ready';

type Known = Pick<MergeData, 'merge' | 'merging' | 'checks' | 'may'>;

export function standingOf({ merge, merging, checks }: Known): Standing {
  if (merge.state !== 'open') return merge.state;
  if (merge.merging) return 'merging';
  if (merge.head.gone) return 'no-branch';
  if (merge.base_tip === null) return 'no-base';
  if (merge.draft) return 'draft';
  if (merging.fit !== 'clean') return merging.fit;
  const isWaiting = checks.state === 'pending' || checks.state === 'failure';
  return merging.obstacles.length > 0 || isWaiting ? 'blocked' : 'ready';
}

/** Rules can ask for checks that have not reported anything yet. */
export function missingChecks({ merging, checks }: Pick<Known, 'merging' | 'checks'>) {
  return merging.obstacles
    .filter(({ kind }) => kind === 'checks')
    .flatMap(({ names }) => names)
    .filter((name) => !checks.items.some(({ context }) => context === name));
}

/** What the form for merging offers. */
export interface Offer {
  /** Merge it now. */
  now: boolean;
  /** Merge it by itself, once nothing is against it any more. */
  later: boolean;
  /** Merging now goes against a rule, and has to be asked for as that. */
  isForced: boolean;
}

/**
 * Whoever may merge gets a form. Checks that no rule asks for do not hinder anybody, but it is told
 * that they are not done, and the other way is offered first.
 */
export function offerOf(data: Known): Offer | undefined {
  const { may, merging } = data;
  const standing = standingOf(data);
  if (!may.merge || merging.ways.length === 0) return undefined;
  if (standing !== 'ready' && standing !== 'blocked') return undefined;
  if (standing === 'ready') return { now: true, later: false, isForced: false };
  const isAgainst = merging.obstacles.length > 0;
  return {
    now: !isAgainst || merging.by_force,
    later: canPass(merging.obstacles) && merging.asked === null,
    isForced: isAgainst,
  };
}

/** Whether what hinders it can go away without another commit or another rule. */
const canPass = (obstacles: Obstacle[]) =>
  !obstacles.some(({ kind }) => ['not-allowed', 'files', 'too-many-commits'].includes(kind));

/** These make a commit of their own, whose message can be written. */
export const hasMessage = (method: Method) =>
  method === 'merge' || method === 'rebase-merge' || method === 'squash';

/** Whether the page should ask again soon, because the server is at work. In milliseconds. */
export function askAgainIn(data: Known): number | undefined {
  const standing = standingOf(data);
  if (standing === 'merging' || standing === 'unknown') return 1_500;
  if (data.merge.state !== 'open') return undefined;
  return isChecking(data.checks) || data.merging.asked ? 10_000 : undefined;
}

/** One check that failed makes `state` a failure at once, also while others go on. */
export const isChecking = ({ items }: MergeData['checks']) =>
  items.some(({ state }) => state === 'pending');

/** Names of branches may have signs in them that mean something to a shell. */
export const quoted = (name: string) =>
  /^[\w./@+-]+$/.test(name) && !name.startsWith('-') ? name : `'${name.replaceAll("'", `'\\''`)}'`;
