import type { FileChange, Side } from '../../api/shapes-history';

/** A file in a diff, and lines of it. `L` are those of the old file and `R` those of the new one. */
export interface Place {
  path: string;
  side?: 'L' | 'R';
  from?: number;
  to?: number;
}

/** What the file is called in the diff: its new name, or the one it had. */
export const pathOf = (file: FileChange) => sideOf(file)?.path ?? '';
export const sideOf = (file: FileChange): Side | undefined => file.new ?? file.old;

/** `#src/pump.blood:R10-R20`, with what an address can't have written as in all addresses. */
export function writePlace({ path, side, from, to }: Place): string {
  const lines = side && from ? `:${side}${from}${to && to !== from ? `-${side}${to}` : ''}` : '';
  return `#${encodeURIComponent(path).replaceAll('%2F', '/')}${lines}`;
}

export function readPlace(hash: string): Place | undefined {
  const found = /^#([^:]+)(?::([LR])(\d{1,9})(?:-[LR]?(\d{1,9}))?)?$/.exec(hash);
  if (!found?.[1]) return undefined;
  let path: string;
  try {
    path = decodeURIComponent(found[1]);
  } catch {
    return undefined;
  }
  if (!found[2]) return { path };
  const [a, b] = [Number(found[3]), Number(found[4] ?? found[3])];
  if (!a || !b) return { path };
  return { path, side: found[2] as 'L' | 'R', from: Math.min(a, b), to: Math.max(a, b) };
}

const IMAGES = /\.(png|jpe?g|gif|webp|avif|svg|bmp|ico)$/i;
/** Whether browsers show it. A pointer of Git LFS is text, whatever its name says. */
export const isImage = (side?: Side) =>
  side !== undefined &&
  !side.lfs &&
  side.kind !== 'link' &&
  side.kind !== 'submodule' &&
  IMAGES.test(side.path);
