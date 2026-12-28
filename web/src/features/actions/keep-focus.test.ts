import { expect, it } from 'vitest';
import { rowAfter } from './keep-focus';

it('goes to the next row that is still there', () => {
  expect(rowAfter(2, [1, 2, 3, 4], [1, 3, 4])).toBe(3);
  expect(rowAfter(2, [1, 2, 3, 4], [9, 1, 4])).toBe(4);
  // Nothing comes after it.
  expect(rowAfter(4, [1, 2, 3, 4], [1, 2])).toBe(2);
  expect(rowAfter(1, [1], [])).toBeUndefined();
});
