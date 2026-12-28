import { expect, it } from 'vitest';
import type { BranchRule } from '../../api/shapes-settings';
import {
  canMove,
  doorBody,
  isTeam,
  keysIn,
  linesOf,
  listedIn,
  moved,
  nameOfKey,
  whoOf,
} from './rules';

const rule = (fields: object) => fields as BranchRule;

it('reads who may do something', () => {
  expect(whoOf(rule({ enable_push: false, enable_push_whitelist: true }), 'push')).toBe('nobody');
  expect(whoOf(rule({ enable_push: true, enable_push_whitelist: false }), 'push')).toBe('writers');
  expect(whoOf(rule({ enable_push: true, enable_push_whitelist: true }), 'push')).toBe('listed');
  // To merge there is no switch that shuts everybody out.
  expect(whoOf(rule({ enable_merge_whitelist: false }), 'merge')).toBe('writers');
  // Past the rule go those in the list, and never everybody.
  expect(whoOf(rule({ enable_bypass_allowlist: false }), 'bypass')).toBe('nobody');
  expect(whoOf(rule({ enable_bypass_allowlist: true }), 'bypass')).toBe('listed');
});

it('writes people and teams into their own fields, and reads them again', () => {
  const body = doorBody('push', 'listed', ['bo', 'team:crew'], true);
  expect(body).toEqual({
    enable_push: true,
    enable_push_whitelist: true,
    push_whitelist_usernames: ['bo'],
    push_whitelist_teams: ['crew'],
    push_whitelist_deploy_keys: true,
  });
  expect([keysIn(rule(body), 'push'), keysIn(rule(body), 'merge')]).toEqual([true, undefined]);
  expect(doorBody('delete', 'listed', [], true)).not.toHaveProperty('push_whitelist_deploy_keys');
  expect(listedIn(rule(body), 'push')).toEqual(['bo', 'team:crew']);
  expect([isTeam('team:crew'), isTeam('team')]).toEqual([true, false]);
  expect([nameOfKey('team:crew'), nameOfKey('bo')]).toEqual(['crew', 'bo']);
});

it('leaves a list alone that is not used', () => {
  expect(doorBody('push', 'nobody', ['bo'])).toEqual({ enable_push: false });
  expect(doorBody('push', 'writers', ['bo'])).toEqual({
    enable_push: true,
    enable_push_whitelist: false,
  });
  expect(doorBody('merge', 'writers', [])).toEqual({ enable_merge_whitelist: false });
});

it('takes one name from each line', () => {
  expect(linesOf(' build \n\nlint\r\nbuild\n')).toEqual(['build', 'lint']);
});

it('moves a rule only among those of its kind', () => {
  const names = ['main', 'next', 'release/*', '**'];
  expect(names.map((_, at) => canMove(names, at, -1))).toEqual([false, true, false, true]);
  expect(names.map((_, at) => canMove(names, at, 1))).toEqual([true, false, true, false]);
  expect(moved([1, 2, 3], 1, -1)).toEqual([2, 1, 3]);
  expect(moved([1, 2, 3], 1, 1)).toEqual([1, 3, 2]);
});
