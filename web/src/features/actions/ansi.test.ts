import { describe, expect, it } from 'vitest';
import { readColours, withoutColours } from './ansi';

const E = '\x1b[';

describe('colours of a terminal', () => {
  it('leave plain text alone', () => {
    expect(readColours('a <b> c')).toEqual([{ text: 'a <b> c', looks: [] }]);
    expect(readColours('')).toEqual([]);
  });
  it('begin, change and end', () => {
    expect(readColours(`a${E}31mb${E}1mc${E}0md`)).toEqual([
      { text: 'a', looks: [] },
      { text: 'b', looks: ['red'] },
      { text: 'c', looks: ['red', 'bold'] },
      { text: 'd', looks: [] },
    ]);
    expect(readColours(`${E}1;4;92;41mx${E}22;24;39;49my`)).toEqual([
      { text: 'x', looks: ['green', 'on-red', 'bold', 'underline'] },
      { text: 'y', looks: [] },
    ]);
    expect(readColours(`${E}mx`)).toEqual([{ text: 'x', looks: [] }]);
  });
  it('become the nearest of eight', () => {
    for (const [codes, name] of [
      ['38;5;196', 'red'],
      ['38;5;46', 'green'],
      ['38;5;11', 'yellow'],
      ['38;2;20;40;250', 'blue'],
      ['38;5;240', 'black'],
      ['38;2;200;200;210', 'white'],
      ['48;5;226', 'on-yellow'],
    ])
      expect(readColours(`${E}${codes}mx`)[0]?.looks).toEqual([name]);
    // What follows such a colour still counts.
    expect(readColours(`${E}38;5;196;1mx`)[0]?.looks).toEqual(['red', 'bold']);
  });
  it('are all that is taken from a sequence', () => {
    for (const bad of [`${E}2Jx`, `${E}31`, '\x1b]0;title\x07x', '\x1b', `${E}999;-1mx`, '\x1bcx'])
      for (const { text } of readColours(bad)) expect(text).not.toContain('\x1b');
    expect(withoutColours(`${E}1mbold${E}0m plain`)).toBe('bold plain');
  });
});
