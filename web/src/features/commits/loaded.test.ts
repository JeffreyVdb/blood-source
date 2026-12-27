import { afterEach, expect, it, vi } from 'vitest';
import type { CommitRow, CommitsData } from '../../api/shapes-history';
import { loadedFor } from './loaded';

afterEach(() => vi.unstubAllGlobals());

const page = (ids: string[], more: Partial<CommitsData>) =>
  ({
    page: 'commits',
    path: '',
    commits: ids.map((id) => ({ id, parents: [] }) as unknown as CommitRow),
    next: null,
    graph: false,
    trunk: null,
    complete: true,
    changed: false,
    ...more,
  }) as unknown as CommitsData;

it('goes on in the order that the list began with, and says when the time was over', async () => {
  const fetch = vi.fn(async (path: string) => {
    expect(path).toContain('/page/');
    return Response.json(page(['c'], { complete: false }));
  });
  vi.stubGlobal('fetch', fetch);
  const list = loadedFor(page(['a', 'b'], { next: { at: 'a', skip: 100, order: 'date' } }));
  expect(list.cut()).toBe(false);
  await list.load('/a/b/graph');
  expect(fetch.mock.calls.map(([path]) => path)).toEqual([
    '/api/blood-source/v1/page/a/b/graph?at=a&skip=100&order=date&patient=1',
  ]);
  expect(list.rows.map((row) => row.id)).toEqual(['a', 'b', 'c']);
  expect([list.more, list.cut()]).toEqual([false, true]);
});

it('begins again when the first commits are the same but not what follows them', () => {
  const first = page(['a', 'b'], { next: { at: 'a', skip: 100, order: 'date' } });
  const list = loadedFor(first);
  expect(loadedFor({ ...first })).toBe(list);
  expect(loadedFor({ ...first, next: { at: 'c', skip: 100, order: 'date' } })).not.toBe(list);
});
