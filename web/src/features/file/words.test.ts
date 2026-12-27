import { expect, it } from 'vitest';
import { sizeInWords } from '../../app/size';
import { ageOf } from './words';

it('says sizes in few letters', () => {
  expect([0, 1, 999, 1000, 9_940, 45_600, 999_499, 999_700, 5_280_000].map(sizeInWords)).toEqual([
    '0 bytes',
    '1 byte',
    '999 bytes',
    '1.0 KB',
    '9.9 KB',
    '46 KB',
    '999 KB',
    '1.0 MB',
    '5.3 MB',
  ]);
});

it('puts lines into steps by their age', () => {
  const now = Date.parse('2026-01-01T00:00:00Z');
  const ages = ['2026-02-01', '2025-12-20', '2025-08-01', '2025-02-01', '2024-01-01', '2010-01-01'];
  expect(ages.map((day) => ageOf(`${day}T00:00:00Z`, now))).toEqual([0, 0, 1, 2, 3, 4]);
});
