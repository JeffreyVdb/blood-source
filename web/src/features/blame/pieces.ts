import type { BlameRange } from '../../api/shapes-source';
import { BLOCK_LINES } from '../../design/lines';

/** The part of a range that lies in one block of lines. */
export interface Piece {
  range: BlameRange;
  /** Counted from 1 in the file, as in the range. */
  first: number;
  lines: number;
}

/** The ranges cut at the edges of the blocks of `<Code>`, by the first line of each block. */
export function piecesOf(ranges: readonly BlameRange[]): Map<number, Piece[]> {
  const blocks = new Map<number, Piece[]>();
  for (const range of ranges) {
    const end = range.first + range.lines;
    for (let first = range.first; first < end;) {
      const block = first - ((first - 1) % BLOCK_LINES);
      const next = Math.min(end, block + BLOCK_LINES);
      const list = blocks.get(block) ?? [];
      list.push({ range, first, lines: next - first });
      blocks.set(block, list);
      first = next;
    }
  }
  return blocks;
}
