import { describe, expect, it } from 'vitest';
import { paint } from './paint';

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
});
