import { afterEach, expect, it } from 'vitest';
import {
  calendar,
  dateInWords,
  distance,
  isRightToLeft,
  number,
  setDocumentLanguage,
  withOneDigit,
} from './language';

afterEach(() => setDocumentLanguage());

it('says on the document which language it is in', () => {
  document.documentElement.dir = 'rtl';
  expect(isRightToLeft()).toBe(true);
  setDocumentLanguage();
  expect(document.documentElement.lang).toBe('en-GB');
  expect(isRightToLeft()).toBe(false);
});

it('writes numbers and dates as in British English', () => {
  expect(number(1234567)).toBe('1,234,567');
  expect(withOneDigit(2)).toBe('2.0');
  expect(dateInWords(new Date(2026, 2, 1, 12))).toBe('1 March 2026');
  expect(calendar.weekday(4 * 86_400_000)).toBe('Monday');
  expect(distance(-1, 'day')).toBe('yesterday');
  expect(distance(-1, 'year')).toBe('1 year ago');
});
