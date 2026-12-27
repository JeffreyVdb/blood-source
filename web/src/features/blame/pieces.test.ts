import { expect, it } from 'vitest';
import { piecesOf } from './pieces';

it('cuts ranges where the blocks of lines end', () => {
  const range = (first: number, lines: number) => ({ first, lines, commit: 0, original: first });
  const pieces = piecesOf([range(1, 40), range(41, 200), range(241, 60)]);
  const short = [...pieces].map(([block, all]) => [block, all.map((p) => [p.first, p.lines])]);
  expect(short).toEqual([
    [
      1,
      [
        [1, 40],
        [41, 60],
      ],
    ],
    [101, [[101, 100]]],
    [
      201,
      [
        [201, 40],
        [241, 60],
      ],
    ],
  ]);
  expect(piecesOf([]).size).toBe(0);
});
