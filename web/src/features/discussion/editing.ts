/**
 * What the buttons and keys of the Markdown editor do to a text. Nothing here knows about the page:
 * a function gets the text with what is selected, and says what to put in place of which part.
 */

export interface Selected {
  text: string;
  from: number;
  to: number;
}

/** Puts `put` in place of what is between `from` and `to`, and selects a part of the new text. */
export interface Edit {
  from: number;
  to: number;
  put: string;
  select: [from: number, to: number];
}

export type Format =
  'heading' | 'bold' | 'italic' | 'code' | 'link' | 'quote' | 'list' | 'numbers' | 'tasks';

/** The text after an edit. */
export const applied = (text: string, edit: Edit) =>
  text.slice(0, edit.from) + edit.put + text.slice(edit.to);

export function format(at: Selected, what: Format): Edit {
  switch (what) {
    case 'bold':
      return around(at, '**');
    case 'italic':
      return around(at, '_');
    case 'code':
      return code(at);
    case 'link':
      return link(at);
    case 'heading':
      return lines(at, /^#{1,6} +/, () => '### ');
    case 'quote':
      return lines(at, /^> ?/, () => '> ');
    case 'list':
      return lines(at, /^[-*+] +(?!\[[ xX]\] )/, () => '- ');
    case 'numbers':
      return lines(at, /^\d+[.)] +/, (n) => `${n}. `);
    case 'tasks':
      return lines(at, /^[-*+] +\[[ xX]\] +/, () => '- [ ] ');
  }
}

/** Marks before and after the words. Those that are there already go away. */
function around({ text, from, to }: Selected, mark: string): Edit {
  // Blanks at the ends stay outside: Markdown takes `** word **` for stars.
  const chosen = text.slice(from, to);
  const start = from + (chosen.length - chosen.trimStart().length);
  const end = Math.max(start, to - (chosen.length - chosen.trimEnd().length));
  const words = text.slice(start, end);
  const { length } = mark;
  if (words.length >= 2 * length && words.startsWith(mark) && words.endsWith(mark)) {
    const inside = words.slice(length, -length);
    return { from: start, to: end, put: inside, select: [start, start + inside.length] };
  }
  if (text.slice(start - length, start) === mark && text.slice(end, end + length) === mark) {
    const select: [number, number] = [start - length, end - length];
    return { from: start - length, to: end + length, put: words, select };
  }
  return {
    from: start,
    to: end,
    put: mark + words + mark,
    select: [start + length, end + length],
  };
}

function code(at: Selected): Edit {
  const words = at.text.slice(at.from, at.to);
  if (!words.includes('\n')) return around(at, '`');
  // As many as it takes for the text to have no end of the block in it.
  const most = Math.max(2, ...[...words.matchAll(/`+/g)].map(([row]) => row.length));
  const fence = '`'.repeat(most + 1);
  const before = at.from === 0 || at.text[at.from - 1] === '\n' ? '' : '\n';
  const after = at.to === at.text.length || at.text[at.to] === '\n' ? '' : '\n';
  const body = words.replace(/\n$/, '');
  const start = at.from + before.length + fence.length + 1;
  return {
    from: at.from,
    to: at.to,
    put: `${before}${fence}\n${body}\n${fence}${after}`,
    select: [start, start + body.length],
  };
}

function link({ text, from, to }: Selected): Edit {
  const words = text.slice(from, to);
  // An address becomes the target, and the words are still to be written.
  if (/^https?:\/\/\S+$/.test(words)) {
    return { from, to, put: `[](${words})`, select: [from + 1, from + 1] };
  }
  const target = from + words.length + 3;
  return { from, to, put: `[${words}](https://)`, select: [target, target + 'https://'.length] };
}

/** Something at the start of each chosen line. If all of them have it, it goes away. */
function lines(at: Selected, has: RegExp, mark: (number: number) => string): Edit {
  const from = at.text.lastIndexOf('\n', at.from - 1) + 1;
  // A selection that ends right after a line break does not mean the line after it.
  const last = at.to > at.from && at.text[at.to - 1] === '\n' ? at.to - 1 : at.to;
  const end = at.text.indexOf('\n', last);
  const to = end < 0 ? at.text.length : end;
  const before = at.text.slice(from, to).split('\n');
  const filled = before.filter((line) => line.trim());
  const isOn = filled.length > 0 && filled.every((line) => has.test(line));
  let count = 0;
  const after = before.map((line) => {
    if (isOn) return line.replace(has, '');
    if (!line.trim() && before.length > 1) return line;
    count += 1;
    return mark(count) + line.replace(ANY_START, '');
  });
  const put = after.join('\n');
  const isPoint = at.from === at.to;
  const point = Math.max(from, at.from + put.length - (to - from));
  return { from, to, put, select: isPoint ? [point, point] : [from, from + put.length] };
}

/** A line is one of these at a time: a list becomes numbers, and not a list of numbers. */
const ANY_START = /^(?:#{1,6} +|> ?|[-*+] +(?:\[[ xX]\] +)?|\d+[.)] +)/;

const ITEM = /^(\s*)(?:([-*+])|(\d{1,9})([.)]))( +)(\[[ xX]\] +)?/;

/**
 * Enter in a list begins the next item. In an empty item it ends the list. Nothing for any other
 * place: then Enter does what it always does.
 */
export function onEnter({ text, from, to }: Selected): Edit | undefined {
  if (from !== to) return undefined;
  const start = text.lastIndexOf('\n', from - 1) + 1;
  const line = text.slice(start, from);
  const found = ITEM.exec(line);
  if (!found) return undefined;
  const [mark, indent = '', bullet, digits, sign, blank = ' ', box] = found;
  const end = text.indexOf('\n', from);
  if (!line.slice(mark.length).trim() && !text.slice(from, end < 0 ? undefined : end).trim()) {
    return { from: start, to: from, put: '', select: [start, start] };
  }
  const next = bullet ?? `${Number(digits) + 1}${sign}`;
  const put = `\n${indent}${next}${blank}${box ? '[ ] ' : ''}`;
  return { from, to, put, select: [from + put.length, from + put.length] };
}

/** What somebody said, as a quotation at the end of a text, with room below for the answer. */
export function quoted(text: string, said: string): Edit {
  const lines = said
    .trim()
    .split('\n')
    .map((line) => (line ? `> ${line}` : '>'));
  const before = !text.trim()
    ? ''
    : text.endsWith('\n\n')
      ? ''
      : text.endsWith('\n')
        ? '\n'
        : '\n\n';
  const put = `${before}${lines.join('\n')}\n\n`;
  const end = text.length + put.length;
  return { from: text.length, to: text.length, put, select: [end, end] };
}

export interface Mention {
  sign: '@' | '#';
  /** Where the sign is. */
  from: number;
  words: string;
}

/**
 * The name of somebody or the number of an issue that is being written right before `at`. Not in
 * an address of mail, and not in code between backticks.
 */
export function mentionAt(text: string, at: number): Mention | undefined {
  const line = text.slice(text.lastIndexOf('\n', at - 1) + 1, at);
  const found = /(^|[\s([{"'“‘*_>/|,;:])([@#])([^\s@#`]{0,60})$/.exec(line);
  if (!found) return undefined;
  const [, , sign, words = ''] = found;
  if (sign === '@' && !/^[\w.-]*$/.test(words)) return undefined;
  if ((line.slice(0, line.length - words.length - 1).match(/`/g)?.length ?? 0) % 2)
    return undefined;
  return { sign: sign as Mention['sign'], from: at - words.length - 1, words };
}

/** What an uploaded file is called in a text: `![name](address)` for a picture. */
export function linkTo(file: { name: string; uuid: string; isPicture: boolean }): string {
  const name = file.name.replace(/\s+/g, ' ').replace(/[\\[\]`*_<>&!]/g, '\\$&');
  return `${file.isPicture ? '!' : ''}[${name}](/attachments/${file.uuid})`;
}

/** Puts something on a line of its own. The selection comes after it. */
export function onOwnLine(text: string, at: number, put: string): Edit {
  const before = at === 0 || text[at - 1] === '\n' ? '' : '\n';
  const after = text[at] === '\n' ? '' : '\n';
  const end = at + before.length + put.length + 1;
  return { from: at, to: at, put: before + put + after, select: [end, end] };
}

/** Where a place in a text is after somebody typed. What they type there comes after it. */
export function moved(before: string, after: string, at: number): number {
  const most = Math.min(before.length, after.length);
  let start = 0;
  while (start < most && before[start] === after[start]) start += 1;
  if (at <= start) return at;
  let end = 0;
  while (end < most - start && before.at(-1 - end) === after.at(-1 - end)) end += 1;
  return at >= before.length - end ? at + after.length - before.length : after.length - end;
}
