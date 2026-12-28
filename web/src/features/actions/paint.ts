import { readColours, type Piece } from './ansi';

/** What a line is, by the mark that the runner put before it. */
export type Kind = 'error' | 'warning' | 'notice' | 'debug' | 'group' | 'plain';

const MARK = /^##\[(error|warning|notice|debug|group)\]/;

export interface Part extends Piece {
  /** It is what somebody searches for. */
  isHit: boolean;
}

export interface Painted {
  kind: Kind;
  parts: Part[];
}

/** A line of the log with its colours, and with the words in it that somebody looks for. */
export function paint(text: string, words: string): Painted {
  const pieces = readColours(text);
  const found = MARK.exec(pieces[0]?.text ?? '');
  if (found) pieces[0]!.text = pieces[0]!.text.slice(found[0].length);
  const kind = (found?.[1] ?? 'plain') as Kind;
  return { kind, parts: withHits(pieces, words) };
}

function withHits(pieces: Piece[], words: string): Part[] {
  const plain = lower(pieces.map(({ text }) => text).join(''));
  const find = lower(words);
  const parts: Part[] = [];
  let hit = find ? plain.indexOf(find) : -1;
  let at = 0;
  for (const { text, looks } of pieces) {
    const end = at + text.length;
    let done = at;
    const add = (to: number, isHit: boolean) => {
      if (to <= done) return;
      parts.push({ text: text.slice(done - at, to - at), looks, isHit });
      done = to;
    };
    while (hit >= 0 && hit < end) {
      add(hit, false);
      add(Math.min(end, hit + find.length), true);
      // It goes on in the next piece.
      if (hit + find.length > end) break;
      hit = plain.indexOf(find, hit + find.length);
    }
    add(end, false);
    at = end;
  }
  return parts;
}

/** As the server does it: only the letters A to Z have another case, so nothing gets longer. */
const lower = (text: string) => text.replace(/[A-Z]+/g, (letters) => letters.toLowerCase());
