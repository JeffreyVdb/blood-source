import { describe, expect, it } from 'vitest';
import * as t from '#texts/secrets';
import { isShort, wrongName } from './names';

describe('the name of a secret', () => {
  it.each([
    ['', t.enterName],
    ['9_LIVES', t.badName],
    ['A-KEY', t.badName],
    ['A KEY', t.badName],
    ['github_token', t.takenName],
    ['FORGEJO_X', t.takenName],
    ['BLOOD_X', t.takenName],
    ['_x9', undefined],
    ['MY_GITHUB_TOKEN', undefined],
  ])('%j', (name, wrong) => {
    expect(wrongName(name)).toBe(wrong);
  });
});

it('a value is too short to be hidden in bytes, not in characters', () => {
  expect(['', 'ab', ' ab\n', 'abc', 'é', '鍵'].map(isShort)).toEqual([
    true,
    true,
    true,
    false,
    true,
    false,
  ]);
});
