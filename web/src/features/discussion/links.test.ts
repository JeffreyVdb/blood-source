import { expect, test } from 'vitest';
import { readNamed } from './links';

const SITE = 'https://git.example';
const read = (text: string) => readNamed(text, SITE);

test('an issue has a number, a place or an address', () => {
  expect(read('12')).toEqual({ index: 12 });
  expect(read(' #12 ')).toEqual({ index: 12 });
  expect(read('#12 The door squeaks')).toEqual({ index: 12 });
  expect(read('bob/tools.x#7')).toEqual({ index: 7, owner: 'bob', repo: 'tools.x' });
  expect(read(`${SITE}/bob/tools/issues/7#issuecomment-3`)).toEqual({
    index: 7,
    owner: 'bob',
    repo: 'tools',
  });
  expect(read(`${SITE}/bob/tools/pulls/7/files`)).toEqual({
    index: 7,
    owner: 'bob',
    repo: 'tools',
  });
});

test('anything else is no issue', () => {
  for (const text of [
    '',
    '#',
    '0',
    '#0',
    '-1',
    '1.5',
    'door',
    'bob/tools',
    'bob/tools12',
    'bob#1',
    '1'.repeat(16),
    'https://elsewhere.example/bob/tools/issues/7',
    `${SITE}/bob/tools/issues`,
    'javascript:7',
  ])
    expect(read(text), text).toBeUndefined();
});
