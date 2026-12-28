import { describe, expect, it } from 'vitest';
import { MOST_SECONDS, readDuration, typedDuration } from './duration';

describe('how long something took', () => {
  it.each([
    ['1h 30m', 5400],
    ['1h30m', 5400],
    ['1:30', 5400],
    ['45m', 2700],
    ['1.5 h', 5400],
    ['1,5h', 5400],
    ['2 hours 5 minutes 3 seconds', 7503],
    [' 90 MIN ', 5400],
    ['1s', 1],
    ['8784h', MOST_SECONDS],
  ])('reads %s', (text, seconds) => expect(readDuration(text)).toBe(seconds));

  it.each([
    '',
    '5',
    '0m',
    '0.1s',
    '-5m',
    '5m 1h',
    '1h 2h',
    '1:60',
    '1:5',
    '5 moons',
    '5 hats',
    '3d',
    '8785h',
    '99999999h',
    '99999:59',
    'h',
    'soon',
  ])('refuses “%s”', (text) => expect(readDuration(text)).toBeUndefined());

  it('writes what it reads', () => {
    for (const seconds of [1, 60, 3600, 5400, 7503, MOST_SECONDS])
      expect(readDuration(typedDuration(seconds))).toBe(seconds);
  });
});
