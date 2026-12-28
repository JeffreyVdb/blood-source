import { expect, it } from 'vitest';
import type { JobLine } from '../../api/shapes-actions';
import { inOrder } from './JobRows';

const job = (place: number, needs: number[] = [], parent: number | null = null) =>
  ({ place, needs, parent }) as unknown as JobLine;
const places = (jobs: JobLine[]) => inOrder(jobs).map(({ job, depth }) => [job.place, depth]);

it('puts each job after all that it needs', () => {
  // The second job of a matrix gets its number when the others have theirs.
  expect(places([job(0), job(1, [0]), job(2, [1, 3]), job(3, [0])])).toEqual([
    [0, 0],
    [1, 0],
    [3, 0],
    [2, 0],
  ]);
});

it('puts the jobs of a called workflow below the one that calls', () => {
  expect(places([job(0), job(1, [0]), job(2, [], 0), job(3, [2], 0)])).toEqual([
    [0, 0],
    [2, 1],
    [3, 1],
    [1, 0],
  ]);
});

it('loses none, also when they wait for each other or for one that is not there', () => {
  expect(places([job(0, [1]), job(1, [0]), job(2, [9], 8)])).toHaveLength(3);
});
