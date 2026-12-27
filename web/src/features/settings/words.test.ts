import { expect, test } from 'vitest';
import { scopesInWords } from '../account-settings/scopes';
import { browserInWords, counted, sizeInWords } from './words';

test('sizes', () => {
  expect(sizeInWords(0)).toBe('0 bytes');
  expect(sizeInWords(1023)).toBe('1,023 bytes');
  expect(sizeInWords(1536)).toBe('1.5 KiB');
  expect(sizeInWords(200 * 1024 ** 2)).toBe('200 MiB');
  expect(sizeInWords(5000 * 1024 ** 4)).toBe('5,000 TiB');
});

test('counts', () => {
  expect(counted(1, 'repository', 'repositories')).toBe('1 repository');
  expect(counted(10_000, 'account')).toBe('10,000 accounts');
});

test('browsers, and what is none', () => {
  const chrome =
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/143.0 Safari/537.36';
  expect(browserInWords(chrome)).toBe('Chrome on Windows');
  expect(browserInWords(`${chrome} Edg/143.0`)).toBe('Edge on Windows');
  expect(
    browserInWords('Mozilla/5.0 (Android 16; Mobile; rv:140.0) Gecko/140.0 Firefox/140.0'),
  ).toBe('Firefox on Android');
  expect(browserInWords('curl/8.17')).toBe('curl/8.17');
  expect(browserInWords('')).toBe('An unknown program');
});

test('scopes, also those that this interface does not know', () => {
  expect(scopesInWords(['read:repository', 'write:user'])).toBe(
    'Repositories: read, Your account: read and write',
  );
  expect(scopesInWords(['all'])).toBe('Everything: read and write');
  expect(scopesInWords(['read:something'])).toBe('read:something: read');
});
