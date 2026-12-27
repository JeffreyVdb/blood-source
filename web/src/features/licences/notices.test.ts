import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
import { readNotices } from './notices';

const file = readFileSync('../THIRD-PARTY-NOTICES.md', 'utf8');

it('finds everybody whose work is in the binary', () => {
  const notices = readNotices(file);
  const names = notices.map(({ name }) => name.replace(/ [\d.]+$/, ''));
  for (const name of [
    'Blood',
    'SQLite',
    'solid-js',
    '@solidjs/web',
    'Hanken Grotesk',
    'Commit Mono',
  ])
    expect(names).toContain(name);
  for (const { name, parts } of notices) {
    expect(parts[0]?.full, name).toBe(false);
    if (!name.startsWith('SQLite'))
      expect(
        parts.some(({ full }) => full),
        name,
      ).toBe(true);
  }
});

it('leaves headings inside a text where they are', () => {
  const [one, two, ...more] = readNotices(
    '# T\n\n## A 1 (MIT)\n\nFrom a.\n\n````text\n## B (X)\n```\n  c\n````\n\n## D (ISC)\n\nd\n',
  );
  expect(one).toEqual({
    name: 'A 1',
    licence: 'MIT',
    parts: [
      { text: 'From a.', full: false },
      { text: '## B (X)\n```\n  c', full: true },
    ],
  });
  expect(two).toEqual({ name: 'D', licence: 'ISC', parts: [{ text: 'd', full: false }] });
  expect(more).toEqual([]);
});
