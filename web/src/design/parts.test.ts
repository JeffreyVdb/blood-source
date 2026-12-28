import { expect, it } from 'vitest';
import { hash, initials } from './Avatar';
import { howLongAgo } from './Time';

const MINUTE = 60_000;
const DAY = 1440 * MINUTE;

it('says how long ago something was', () => {
  const now = Date.parse('2026-12-27T12:00:00Z');
  const ago = (ms: number) => howLongAgo(now - ms, now);
  expect(ago(20_000)).toBe('just now');
  expect(ago(-5000)).toBe('in a moment');
  expect(ago(5 * MINUTE)).toBe('5 minutes ago');
  expect(ago(DAY)).toBe('yesterday');
  expect(ago(3 * DAY)).toBe('3 days ago');
  expect(ago(400 * DAY)).toBe('1 year ago');
  expect(ago(-2 * 60 * MINUTE)).toBe('in 2 hours');
});

it('makes initials of any name', () => {
  expect(initials('Ada Fox')).toBe('AF');
  expect(initials('ada')).toBe('A');
  expect(initials('blood-bank')).toBe('BB');
  expect(initials('Élodie van der Berg')).toBe('ÉB');
  expect(initials(' ')).toBe('');
});

it('has the same cell for the same account', () => {
  expect(hash('Ada')).toBe(hash('ada'));
  expect(hash('ada')).not.toBe(hash('bo'));
  // The server draws the same cells: server/src/avatars/cell.blood has these numbers too.
  expect([hash('ada'), hash('Engine'), hash('bob-2')]).toEqual([943263163, 3993360443, 4129317227]);
});
