import { expect, test } from 'vitest';
import type { Rights } from '../../api/shapes-people';
import { PARTS, rightsInWords, unitsFrom } from './team-parts';

const none: Rights = {
  code: 'none',
  issues: 'none',
  merge_requests: 'none',
  projects: 'none',
  actions: 'none',
  releases: 'none',
  wiki: 'none',
  packages: 'none',
};

test('what a team gives is said in words', () => {
  expect(rightsInWords(none)).toEqual(['Gives no rights yet']);
  expect(rightsInWords({ ...none, code: 'read' })).toEqual(['Reads: Code']);
  expect(rightsInWords({ ...none, code: 'read', issues: 'write', wiki: 'write' })).toEqual([
    'Writes: Issues, Wiki',
    'Reads: Code',
  ]);
});

test('every part goes to the server, also one without a right', () => {
  expect(PARTS.map(({ part }) => part).sort()).toEqual(Object.keys(none).sort());
  const sent = unitsFrom({ name: 'x', 'right-issues': 'write', 'right-code': 'read' });
  expect(Object.keys(sent)).toHaveLength(8);
  expect(sent).toMatchObject({ 'repo.issues': 'write', 'repo.code': 'read', 'repo.pulls': 'none' });
});
