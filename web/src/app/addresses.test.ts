import { expect, it } from 'vitest';
import names from '../../../server/src/names/names.blood?raw';
import { FILES } from '../../build/fixed-files';
import router from './router.ts?raw';

const words = (source: string, form: RegExp) => [...source.matchAll(form)].map((m) => m[1] ?? '');

it('reserves the first part of every address, so that no account can have it as its name', () => {
  const reserved = words(/fn reserved\(\)[^{]*\{([^}]*)\}/.exec(names)?.[1] ?? '', /"([^"]+)"/g);
  const paths = [...words(router, /path: '([^'*]+)'/g), ...Object.keys(FILES), 'index.html'];
  expect(paths).toContain('/user/login');
  for (const path of paths) {
    const first = path.replace(/^\//, '').split('/')[0];
    if (first) expect(reserved, `${path} in bs.names.reserved`).toContain(first);
  }
});
