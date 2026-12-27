import { expect, it } from 'vitest';
import names from '../../../server/src/names/names.blood?raw';
import { FILES } from '../../build/fixed-files';
import type { Repo } from '../api/shapes';
import { encodePath, pointAddress } from './addresses';
import { ROUTES } from './router';

const words = (source: string, form: RegExp) => [...source.matchAll(form)].map((m) => m[1] ?? '');

it('reserves the first part of every address, so that no account can have it as its name', () => {
  const reserved = words(/fn reserved\(\)[^{]*\{([^}]*)\}/.exec(names)?.[1] ?? '', /"([^"]+)"/g);
  const paths = [...ROUTES.map((route) => route.path), ...Object.keys(FILES), 'index.html'];
  expect(paths).toContain('/user/login');
  for (const path of paths) {
    const first = path.replace(/^\//, '').split('/')[0];
    // `:name` is the name of an account itself.
    if (first && !/^[:*]/.test(first)) {
      expect(reserved, `${path} in bs.names.reserved`).toContain(first);
    }
  }
});

it('encodes each part of a path, and leaves the slashes', () => {
  expect(encodePath('a file & more #1/ä?.md')).toBe('a%20file%20%26%20more%20%231/%C3%A4%3F.md');
});

it('has one address for the first page of a repository', () => {
  const repo = { owner: 'ada', name: 'engine', default_branch: 'main' } as Repo;
  expect(pointAddress(repo, { kind: 'branch', name: 'main' })).toBe('/ada/engine');
  expect(pointAddress(repo, { kind: 'branch', name: 'main' }, 'src')).toBe(
    '/ada/engine/src/branch/main/src',
  );
  expect(pointAddress(repo, { kind: 'tag', name: 'main' })).toBe('/ada/engine/src/tag/main');
  expect(pointAddress(repo, { kind: 'branch', name: 'main' }, '', 'commits')).toBe(
    '/ada/engine/commits/branch/main',
  );
});
