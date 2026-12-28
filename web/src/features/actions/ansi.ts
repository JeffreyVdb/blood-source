/**
 * The colours of a terminal, as names of classes. The server leaves only sequences for colours in a line.
 * Whatever else is there is dropped, and what is left goes into the page as text.
 */
export interface Piece {
  text: string;
  /** `red`, `bold` and others, for `class="ansi-red"`. */
  looks: string[];
}

const NAMES = ['black', 'red', 'green', 'yellow', 'blue', 'magenta', 'cyan', 'white'];

interface Look {
  color?: string;
  ground?: string;
  bold?: boolean;
  dim?: boolean;
  italic?: boolean;
  underline?: boolean;
  inverse?: boolean;
}

const SEQUENCE = /\x1b(?:\[([\d;:]*)([@-~])|\][^\x07\x1b]*(?:\x07|\x1b\\)?|.?)/g;

/**
 * The pieces of a line, each with another look than the one before. After `most` of them the rest of the line
 * is one plain piece: a line can change its colour thousands of times, and the page would stand still.
 */
export function readColours(line: string, most = Infinity): Piece[] {
  if (!line.includes('\x1b')) return line ? [{ text: line, looks: [] }] : [];
  const pieces: Piece[] = [];
  let look: Look = {};
  let done = 0;
  const add = (text: string) => {
    if (!text) return;
    const looks = looksOf(look);
    const last = pieces.at(-1);
    if (last && last.looks.join() === looks.join()) last.text += text;
    else pieces.push({ text, looks });
  };
  for (const found of line.matchAll(SEQUENCE)) {
    add(line.slice(done, found.index));
    done = found.index + found[0].length;
    if (pieces.length >= most) {
      look = {};
      add(withoutColours(line.slice(done)));
      return pieces;
    }
    if (found[2] === 'm') look = changed(look, found[1] ?? '');
  }
  add(line.slice(done));
  return pieces;
}

/** The line without its colours: what somebody searches in. */
export const withoutColours = (line: string) => line.replace(SEQUENCE, '');

function looksOf(look: Look): string[] {
  const looks: string[] = [];
  if (look.color) looks.push(look.color);
  if (look.ground) looks.push(`on-${look.ground}`);
  for (const name of ['bold', 'dim', 'italic', 'underline', 'inverse'] as const)
    if (look[name]) looks.push(name);
  return looks;
}

function changed(before: Look, codes: string): Look {
  const look = { ...before };
  const all = codes.split(/[;:]/).map(Number);
  for (let at = 0; at < all.length; at += 1) {
    const code = all[at] ?? 0;
    if (code === 0) for (const key of Object.keys(look) as (keyof Look)[]) delete look[key];
    else if (code === 1) look.bold = true;
    else if (code === 2) look.dim = true;
    else if (code === 3) look.italic = true;
    else if (code === 4) look.underline = true;
    else if (code === 7) look.inverse = true;
    else if (code === 22) look.bold = look.dim = false;
    else if (code === 23) look.italic = false;
    else if (code === 24) look.underline = false;
    else if (code === 27) look.inverse = false;
    else if (code === 39) look.color = undefined;
    else if (code === 49) look.ground = undefined;
    else if (code === 38 || code === 48) {
      const [name, used] = readWide(all.slice(at + 1));
      at += used;
      if (code === 38) look.color = name;
      else look.ground = name;
    } else {
      const name = NAMES[code % 10];
      const tens = Math.floor(code / 10);
      if (name && (tens === 3 || tens === 9)) look.color = name;
      if (name && (tens === 4 || tens === 10)) look.ground = name;
    }
  }
  return look;
}

/** One of 256 colours or of all, as the nearest of the eight that can be read on our ground. */
function readWide([kind, a = 0, b = 0, c = 0]: number[]): [string | undefined, number] {
  if (kind === 2) return [nearest(a, b, c), 4];
  if (kind !== 5) return [undefined, 1];
  if (a < 16) return [NAMES[a % 8], 2];
  if (a >= 232) return [a < 244 ? 'black' : 'white', 2];
  const cube = a - 16;
  const part = (n: number) => (n % 6) * 51;
  return [nearest(part(Math.floor(cube / 36)), part(Math.floor(cube / 6)), part(cube)), 2];
}

function nearest(r: number, g: number, b: number): string | undefined {
  const most = Math.max(r, g, b);
  const least = Math.min(r, g, b);
  // Without much colour it is a grey.
  if (most - least < 40) return most < 128 ? 'black' : 'white';
  const half = (most + least) / 2;
  return NAMES[(r > half ? 1 : 0) + (g > half ? 2 : 0) + (b > half ? 4 : 0)];
}
