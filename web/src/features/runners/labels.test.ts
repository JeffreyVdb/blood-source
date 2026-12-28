import { expect, it } from 'vitest';
import { labelsIn } from './labels';

it('labels stand between commas and blanks, none twice', () => {
  expect(labelsIn(' ubuntu-latest, gpu,,gpu\n arm64 ')).toEqual(['ubuntu-latest', 'gpu', 'arm64']);
  expect(labelsIn(' , ')).toEqual([]);
});
