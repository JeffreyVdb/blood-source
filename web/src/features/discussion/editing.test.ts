import { expect, it } from 'vitest';
import { applied, format, mentionAt, onEnter, quoted, type Format } from './editing';

/** `[` and `]` stand for what is selected, `|` for the place of typing. */
function read(marked: string) {
  const point = marked.indexOf('|');
  if (point >= 0) return { text: marked.replace('|', ''), from: point, to: point };
  const from = marked.indexOf('«');
  const to = marked.indexOf('»') - 1;
  return { text: marked.replace(/[«»]/g, ''), from, to };
}
function show(text: string, [from, to]: [number, number]) {
  if (from === to) return `${text.slice(0, from)}|${text.slice(from)}`;
  return `${text.slice(0, from)}«${text.slice(from, to)}»${text.slice(to)}`;
}
function after(marked: string, what: Format) {
  const at = read(marked);
  const edit = format(at, what);
  return show(applied(at.text, edit), edit.select);
}

it('puts marks around words, and takes them away again', () => {
  expect(after('a «word» here', 'bold')).toBe('a **«word»** here');
  expect(after('a **«word»** here', 'bold')).toBe('a «word» here');
  expect(after('a «**word**» here', 'bold')).toBe('a «word» here');
  expect(after('a | here', 'italic')).toBe('a _|_ here');
  expect(after('a« word »here', 'bold')).toBe('a **«word»** here');
  expect(after('« »', 'bold')).toBe(' **|**');
});

it('makes code of words in a line, and a block of several lines', () => {
  expect(after('run «make» now', 'code')).toBe('run `«make»` now');
  expect(after('«a\nb»', 'code')).toBe('```\n«a\nb»\n```');
  expect(after('so: «a\n```\nb» yes', 'code')).toBe('so: \n````\n«a\n```\nb»\n````\n yes');
});

it('makes a link of words or of an address', () => {
  expect(after('see «this»', 'link')).toBe('see [this](«https://»)');
  expect(after('see «https://example.org/a»', 'link')).toBe('see [|](https://example.org/a)');
});

it('begins every chosen line, and changes one kind into another', () => {
  expect(after('one\ntw|o\nthree', 'quote')).toBe('one\n> tw|o\nthree');
  expect(after('«one\n\ntwo»', 'numbers')).toBe('«1. one\n\n2. two»');
  expect(after('«1. one\n2. two»', 'tasks')).toBe('«- [ ] one\n- [ ] two»');
  expect(after('«- [ ] one\n- [x] two»', 'tasks')).toBe('«one\ntwo»');
  expect(after('«- [ ] one»', 'list')).toBe('«- one»');
  expect(after('«one\n»two', 'list')).toBe('«- one»\ntwo');
  expect(after('|', 'heading')).toBe('### |');
  expect(after('# tit|le', 'heading')).toBe('tit|le');
});

function enter(marked: string) {
  const at = read(marked);
  const edit = onEnter(at);
  return edit && show(applied(at.text, edit), edit.select);
}
it('goes on with a list on Enter, and ends it in an empty item', () => {
  expect(enter('- one|')).toBe('- one\n- |');
  expect(enter('  * [x] one|')).toBe('  * [x] one\n  * [ ] |');
  expect(enter('9. nine|')).toBe('9. nine\n10. |');
  expect(enter('- one\n- |')).toBe('- one\n|');
  expect(enter('- one\n- |two')).toBe('- one\n- \n- |two');
  expect(enter('words|')).toBeUndefined();
  expect(enter('«- one»')).toBeUndefined();
});

it('quotes below what is there', () => {
  const edit = quoted('Hello', 'one\n\ntwo\n');
  expect(show(applied('Hello', edit), edit.select)).toBe('Hello\n\n> one\n>\n> two\n\n|');
  expect(applied('', quoted('', 'one'))).toBe('> one\n\n');
});

it('finds the name or the issue that is being written', () => {
  const at = (marked: string) => {
    const { text, from } = read(marked);
    const found = mentionAt(text, from);
    return found && found.sign + found.words;
  };
  expect(at('ask @|')).toBe('@');
  expect(at('ask @bo-l| about it')).toBe('@bo-l');
  expect(at('(#12|)')).toBe('#12');
  expect(at('#valve|')).toBe('#valve');
  expect(at('mail bo@example|')).toBeUndefined();
  expect(at('`@bo|')).toBeUndefined();
  expect(at('`a` @bo|')).toBe('@bo');
  expect(at('@bo |')).toBeUndefined();
  expect(at('# |')).toBeUndefined();
});
