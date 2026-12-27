import { expect, it } from 'vitest';
import { share } from './share';

it('keeps what did not change, and only that', () => {
  const old = { repo: { id: 1, name: 'engine' }, entries: [{ name: 'a', id: 'x' }], n: 1 };
  const next = { repo: { id: 1, name: 'engine' }, entries: [{ name: 'a', id: 'y' }], n: 1 };
  const mixed = share(old, next);
  expect(mixed).toEqual(next);
  expect(mixed.repo).toBe(old.repo);
  expect(mixed.entries).not.toBe(old.entries);
});

it('is the old one when nothing changed', () => {
  const old = { list: [{ id: 1 }, { id: 2 }], none: null };
  expect(share(old, structuredClone(old))).toBe(old);
});

it('finds things in a list by their id, wherever they are now', () => {
  const old = [{ id: 'a' }, { id: 'b' }];
  const mixed = share(old, [{ id: 'new' }, { id: 'a' }, { id: 'b' }]);
  expect(mixed.map((item) => item.id)).toEqual(['new', 'a', 'b']);
  expect(mixed[1]).toBe(old[0]);
  expect(mixed[2]).toBe(old[1]);
});

it('notices a key that is gone', () => {
  const old: object = { a: 1, b: undefined };
  expect(share(old, { a: 1, c: undefined })).toEqual({ a: 1, c: undefined });
});
