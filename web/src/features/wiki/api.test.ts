import { expect, it } from 'vitest';
import { fromBase64, toBase64, wikiAddress } from './api';

it('keeps every letter on its way through Base64', () => {
  for (const text of ['', 'a', 'Blóod 🩸\r\n\tmore', 'ü'.repeat(20_001)])
    expect(fromBase64(toBase64(text))).toBe(text);
  expect(toBase64('é')).toBe('w6k=');
});

it('makes the addresses of pages', () => {
  const repo = { owner: 'ada', name: 'engine' };
  expect(wikiAddress(repo)).toBe('/ada/engine/wiki');
  expect(wikiAddress(repo, 'How-to%3F')).toBe('/ada/engine/wiki/How-to%3F');
  expect(wikiAddress(repo, 'Home', { action: '_revision', skip: 0 })).toBe(
    '/ada/engine/wiki/Home?action=_revision',
  );
  expect(wikiAddress(repo, 'Home', { rev: 'abc' })).toBe('/ada/engine/wiki/Home?rev=abc');
});
