import { expect, it } from 'vitest';
import type { MergeData, Obstacle } from '../../api/shapes-merges';
import { askAgainIn, offerOf, quoted, standingOf } from './standing';

type Known = Pick<MergeData, 'merge' | 'merging' | 'checks' | 'may'>;
interface Changes {
  merge?: object;
  merging?: object;
  checks?: string;
  /** What each check says by itself. */
  items?: string[];
  may?: object;
}
const known = ({
  merge,
  merging,
  checks = '',
  items = checks ? [checks] : [],
  may,
}: Changes = {}) =>
  ({
    merge: { state: 'open', merging: false, draft: false, base_tip: 'a', head: {}, ...merge },
    merging: {
      fit: 'clean',
      obstacles: [],
      by_force: false,
      ways: [{ method: 'merge', title: '', message: '' }],
      asked: null,
      ...merging,
    },
    checks: { state: checks, items: items.map((state) => ({ state })) },
    may: { merge: true, ...may },
  }) as unknown as Known;
const against = (kind: Obstacle['kind']) => [{ kind, has: 0, needs: 1, names: [] }];

it('says first what matters most', () => {
  const all: [Changes, string][] = [
    [{}, 'ready'],
    [{ checks: 'success' }, 'ready'],
    [{ checks: 'warning' }, 'ready'],
    [{ checks: 'pending' }, 'blocked'],
    [{ checks: 'failure' }, 'blocked'],
    [{ merging: { obstacles: against('approvals') } }, 'blocked'],
    [{ merging: { fit: 'conflict', obstacles: against('approvals') } }, 'conflict'],
    [{ merging: { fit: 'nothing' } }, 'nothing'],
    [{ merging: { fit: 'unknown' } }, 'unknown'],
    [{ merge: { draft: true }, merging: { fit: 'conflict' } }, 'draft'],
    [{ merge: { draft: true, base_tip: null } }, 'no-base'],
    [{ merge: { base_tip: null, head: { gone: true } } }, 'no-branch'],
    [{ merge: { merging: true, draft: true } }, 'merging'],
    // The branch is often gone after a merge, and that is nothing to worry about.
    [{ merge: { state: 'merged', head: { gone: true } } }, 'merged'],
    [{ merge: { state: 'closed', merging: true } }, 'closed'],
  ];
  for (const [changes, standing] of all) expect(standingOf(known(changes))).toBe(standing);
});

it('offers a merge to those who may, and never hides that it goes against a rule', () => {
  expect(offerOf(known())).toEqual({ now: true, later: false, isForced: false });
  expect(offerOf(known({ may: { merge: false } }))).toBeUndefined();
  expect(offerOf(known({ merging: { ways: [] } }))).toBeUndefined();
  for (const merge of [{ draft: true }, { state: 'merged' }, { merging: true }])
    expect(offerOf(known({ merge }))).toBeUndefined();

  // Checks that no rule asks for hinder nobody.
  expect(offerOf(known({ checks: 'pending' }))).toEqual({
    now: true,
    later: true,
    isForced: false,
  });

  const obstacles = against('approvals');
  expect(offerOf(known({ merging: { obstacles } }))).toEqual({
    now: false,
    later: true,
    isForced: true,
  });
  expect(offerOf(known({ merging: { obstacles, by_force: true } }))?.now).toBe(true);
  // It is asked for already.
  expect(offerOf(known({ merging: { obstacles, asked: {} } }))?.later).toBe(false);
});

it('does not offer to wait for what never comes by itself', () => {
  for (const kind of ['not-allowed', 'files'] as const)
    expect(offerOf(known({ merging: { obstacles: against(kind) } }))?.later).toBe(false);
});

it('asks again only while the server or a check is at work', () => {
  expect(askAgainIn(known())).toBeUndefined();
  expect(askAgainIn(known({ merge: { merging: true } }))).toBe(1_500);
  expect(askAgainIn(known({ merging: { fit: 'unknown' } }))).toBe(1_500);
  expect(askAgainIn(known({ checks: 'pending' }))).toBe(10_000);
  // One has failed, and the others go on.
  expect(askAgainIn(known({ checks: 'failure', items: ['failure', 'pending'] }))).toBe(10_000);
  expect(askAgainIn(known({ checks: 'failure', items: ['failure', 'success'] }))).toBeUndefined();
  expect(askAgainIn(known({ merging: { asked: {} } }))).toBe(10_000);
  expect(askAgainIn(known({ checks: 'pending', merge: { state: 'closed' } }))).toBeUndefined();
});

it('writes names of branches so that a shell takes them as they are', () => {
  expect(quoted('fix/pump-2')).toBe('fix/pump-2');
  expect(quoted('a;b')).toBe("'a;b'");
  expect(quoted("it's")).toBe(`'it'\\''s'`);
  expect(quoted('$(true)')).toBe("'$(true)'");
  expect(quoted('-f')).toBe("'-f'");
});
