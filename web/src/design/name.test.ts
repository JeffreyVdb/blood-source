import { expect, it } from 'vitest';
import { inText, shown } from './Name';

it('replaces what turns the text around a name', () => {
  for (const code of [0x85, 0x061c, 0x200e, 0x200f, 0x2028, 0x202a, 0x202e, 0x2066, 0x2069])
    expect(shown(`a${String.fromCharCode(code)}b`)).toBe('a\ufffdb');
  expect(shown('feat/größe-日本-שלום')).toBe('feat/größe-日本-שלום');
});

it('keeps a name from right to left apart from the text around it', () => {
  expect(inText('main')).toBe('main');
  expect(inText('שלום')).toBe('\u2068שלום\u2069');
  // It cannot end that by itself.
  expect(inText('ש\u2069x')).toBe('\u2068ש\ufffdx\u2069');
});
