import { expect, it } from 'vitest';
import { kindInWords, minutesOf } from './task-kinds';

it('reads how often something repeats', () => {
  expect(minutesOf('@every 5m')).toBe(5);
  expect(minutesOf('@every 1h')).toBe(60);
  expect(minutesOf('@every 1h30m')).toBe(90);
  expect(minutesOf('@every 120s')).toBe(2);
  for (const rule of ['@every 90s', '@every 0m', '@every ', '30 2 * * *', '@daily', ''])
    expect(minutesOf(rule)).toBeUndefined();
});

it('shows the name of a kind that it does not know', () => {
  expect(kindInWords('cleanup').about).toBeTruthy();
  expect(kindInWords('runner.start')).toEqual({ name: 'runner.start' });
  expect(kindInWords('constructor')).toEqual({ name: 'constructor' });
});
