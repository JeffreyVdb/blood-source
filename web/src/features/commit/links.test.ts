import { expect, it } from 'vitest';
import { linked } from './links';

const hrefs = (text: string) =>
  linked(text)
    .map((part) => part.href)
    .filter(Boolean);

it('finds addresses and nothing that runs', () => {
  expect(hrefs('See https://a.example/x?b=1&c=2, and <http://b.example>.')).toEqual([
    'https://a.example/x?b=1&c=2',
    'http://b.example',
  ]);
  expect(hrefs('(https://a.example/Blood_(film))')).toEqual(['https://a.example/Blood_(film)']);
  for (const none of ['javascript:alert(1)', 'data:text/html,x', 'xhttps://a', 'https://', '//a.b'])
    expect(hrefs(none), none).toEqual([]);
});

it('loses no text', () => {
  for (const text of [
    '',
    'a',
    'https://a.example.',
    '"https://a.example"><script>',
    'x https://[ y',
  ])
    expect(
      linked(text)
        .map((part) => part.text)
        .join(''),
    ).toBe(text);
});
