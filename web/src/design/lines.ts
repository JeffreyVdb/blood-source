import type { Code } from '../api/shapes';

/** The arithmetic of lines of code, apart from the page, so that it can be tested alone. */

/** Some lines, both ends included, counted from 1. */
export interface Range {
  from: number;
  to: number;
}

/** `#L10` or `#L10-L20`, also written backwards. Nothing for anything else. */
export function readRange(hash: string): Range | undefined {
  const found = /^#?L(\d{1,9})(?:-L?(\d{1,9}))?$/.exec(hash);
  if (!found) return undefined;
  const a = Number(found[1]);
  const b = Number(found[2] ?? found[1]);
  if (a === 0 || b === 0) return undefined;
  return { from: Math.min(a, b), to: Math.max(a, b) };
}

export function writeRange({ from, to }: Range): string {
  return from === to ? `#L${from}` : `#L${from}-L${to}`;
}

/** How many characters wide the widest line is, with a tab every four. */
export function widest(lines: string[]): number {
  let most = 0;
  for (const line of lines) {
    // Only a line with a tab can be wider than it is long.
    const width = line.includes('\t') ? widthOf(line) : line.length;
    if (width > most) most = width;
  }
  return most;
}

const TAB = 4;
function widthOf(line: string): number {
  let width = 0;
  for (let at = 0; at < line.length; at += 1) {
    width += line.charCodeAt(at) === 9 ? TAB - (width % TAB) : 1;
  }
  return width;
}

/** The classes behind the numbers in `marks`: docs/WEB.md. */
export const CLASSES = ['', 'kw', 'ty', 'at', 'fn', 'st', 'nu', 'co'];

/** One line with its colours, as elements. Text stays text. */
export function paintLine(into: Node, line: string, marks: number[] = []) {
  let done = 0;
  for (let at = 0; at + 2 < marks.length; at += 3) {
    const [start = 0, length = 0, kind = 0] = marks.slice(at, at + 3);
    const name = CLASSES[kind];
    if (!name || start < done || length <= 0) continue;
    if (start > done) into.appendChild(document.createTextNode(line.slice(done, start)));
    const part = document.createElement('i');
    part.className = name;
    part.textContent = line.slice(start, start + length);
    into.appendChild(part);
    done = start + length;
  }
  if (done < line.length) into.appendChild(document.createTextNode(line.slice(done)));
}

/** Lines that are drawn together. Everything about them is the same whether they are colourful. */
export interface Block {
  first: number;
  lines: string[];
  marks: number[][];
}

export const BLOCK_LINES = 100;

/** The height of a line in pixels, `--code-line` in ui/tokens.css. */
export const LINE = 24;

export function blocksOf(code: Code): Block[] {
  const blocks: Block[] = [];
  for (let at = 0; at < code.lines.length; at += BLOCK_LINES) {
    blocks.push({
      first: at + 1,
      lines: code.lines.slice(at, at + BLOCK_LINES),
      marks: code.marks.slice(at, at + BLOCK_LINES),
    });
  }
  return blocks;
}
