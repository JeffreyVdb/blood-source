import { describe, expect, it } from 'vitest';
import { MOST_MARKS, MOST_PIECES, paint } from './paint';

const E = '\x1b[';
const hits = (text: string, words: string) =>
  paint(text, words)
    .parts.filter(({ isHit }) => isHit)
    .map(({ text }) => text);

describe('a line of a log', () => {
  it('says what it is, and the mark is not shown', () => {
    expect(paint('##[error]It broke', '')).toEqual({
      kind: 'error',
      parts: [{ text: 'It broke', looks: [], isHit: false }],
    });
    expect(paint('a ##[error]b', '').kind).toBe('plain');
    expect(paint('##[else]b', '').parts[0]?.text).toBe('##[else]b');
    expect(paint('', 'x')).toEqual({ kind: 'plain', parts: [] });
  });
  it('shows every place with the words, also over a change of colour', () => {
    expect(hits('Make, make and MAKE', 'make')).toEqual(['Make', 'make', 'MAKE']);
    expect(hits(`ab${E}31mcd${E}0mef`, 'BCDE')).toEqual(['b', 'cd', 'e']);
    expect(hits(`aa${E}1maa`, 'aaa')).toEqual(['aa', 'a']);
    expect(hits('nothing', 'x')).toEqual([]);
    const whole = paint(`ab${E}31mcd${E}0mef`, 'bcd').parts.map(({ text }) => text);
    expect(whole.join('')).toBe('abcdef');
  });
  it('has few pieces however often the colour changes, and all of its text', () => {
    const { parts } = paint(`${E}31ma${E}32mb`.repeat(7000), '');
    expect(parts).toHaveLength(MOST_PIECES + 1);
    expect(parts.at(-1)?.looks).toEqual([]);
    expect(parts.map(({ text }) => text).join('')).toBe('ab'.repeat(7000));
  });
  it('has few marks however often the words are in it, and all of its text', () => {
    const line = 'a'.repeat(60_000);
    const { parts } = paint(line, 'a');
    expect(parts.filter(({ isHit }) => isHit)).toHaveLength(MOST_MARKS);
    expect(parts).toHaveLength(MOST_MARKS + 1);
    expect(parts.map(({ text }) => text).join('')).toBe(line);
    // Both at once.
    const both = paint(`${E}31ma${E}32mb`.repeat(7000), 'b').parts;
    expect(both.length).toBeLessThan(2 * (MOST_MARKS + MOST_PIECES));
    expect(both.map(({ text }) => text).join('')).toBe('ab'.repeat(7000));
  });
  it('makes one piece of neighbours that look the same', () => {
    expect(paint(`${E}31ma${E}31mb${E}1m${E}22mc`, '').parts).toEqual([
      { text: 'abc', looks: ['red'], isHit: false },
    ]);
  });
});
