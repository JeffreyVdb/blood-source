import { readdirSync, readFileSync } from 'node:fs';
import { expect, it } from 'vitest';

it('knows only codes that the server has', () => {
  const list = readFileSync('../server/src/errors/codes.txt', 'utf8');
  const known = new Set(['unreachable', 'bad-format', ...list.match(/^[a-z][a-z0-9-]*/gm)!]);
  const used = readdirSync('src', { recursive: true, encoding: 'utf8' })
    .filter((name) => /\.tsx?$/.test(name) && !name.includes('.test.'))
    .flatMap((name) => [...readFileSync(`src/${name}`, 'utf8').matchAll(/\.code === '([^']*)'/g)])
    .map(([, code]) => code!);
  expect(used.length).toBeGreaterThan(5);
  expect(used.filter((code) => !known.has(code))).toEqual([]);
});
