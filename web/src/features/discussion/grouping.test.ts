import { expect, it } from 'vitest';
import type { TimelineEntry } from '../../api/shapes-issues';
import { grouped, outcome, stretches, withPart } from './grouping';

let id = 0;
const entry = (kind: string, seconds: number, account: string | null = 'ada', label = 1) =>
  ({
    id: (id += 1),
    kind,
    at: new Date(1_750_000_000_000 + seconds * 1000).toISOString(),
    actor: { name: account ?? '', account, agent: false },
    detail: { label },
  }) as TimelineEntry;

it('puts what one person does within a minute into one line', () => {
  const kinds = (entries: TimelineEntry[]) => grouped(entries).map((group) => group.length);
  expect(kinds([entry('labelled', 0), entry('unlabelled', 5), entry('labelled', 30)])).toEqual([3]);
  expect(kinds([entry('labelled', 0), entry('labelled', 5, 'bo')])).toEqual([1, 1]);
  expect(kinds([entry('labelled', 0), entry('labelled', 61)])).toEqual([1, 1]);
  expect(kinds([entry('labelled', 0), entry('assigned', 1), entry('labelled', 2)])).toEqual([
    1, 1, 1,
  ]);
  expect(kinds([entry('comment', 0), entry('comment', 1)])).toEqual([1, 1]);
  // Two accounts that are gone need not be the same one.
  expect(kinds([entry('labelled', 0, null), entry('labelled', 1, null)])).toEqual([1, 1]);
});

it('leaves out what was undone at once', () => {
  const of = (group: TimelineEntry[]) => {
    const { added, removed } = outcome(group, 'labelled', ({ detail }) => detail.label);
    return [added.map((e) => e.detail.label), removed.map((e) => e.detail.label)];
  };
  const [on, off] = ['labelled', 'unlabelled'];
  expect(of([entry(on, 0, 'ada', 1), entry(off, 1, 'ada', 2)])).toEqual([[1], [2]]);
  expect(of([entry(on, 0, 'ada', 1), entry(on, 1, 'ada', 2), entry(off, 2, 'ada', 1)])).toEqual([
    [2],
    [],
  ]);
  expect(of([entry(on, 0, 'ada', 1), entry(off, 1, 'ada', 1)])).toEqual([[1], [1]]);
});

it('knows where parts of a timeline are missing', () => {
  const part = (part: number) => ({ part, items: [entry('comment', part)] });
  expect(stretches([part(1), part(2), part(7)], 50)).toMatchObject([
    { kind: 'entries', first: 1, items: [{}, {}] },
    { kind: 'gap', from: 3, to: 6, count: 200 },
    { kind: 'entries', first: 7 },
  ]);
  expect(stretches([part(1)], 50)).toHaveLength(1);
});

it('asks for one more part, and never for too many', () => {
  expect(withPart([1, 9], 2, 9)).toBe('2');
  expect(withPart([1, 2, 9], 3, 9)).toBe('2,3');
  const many = Array.from({ length: 19 }, (_, n) => n + 1);
  const next = withPart([...many, 200], 20, 200).split(',');
  expect(next).toHaveLength(18);
  expect(next).toContain('20');
  expect(next).not.toContain('2');
});
