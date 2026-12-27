import type { Entry } from '../../api/shapes';

const NAMES = /\.(png|jpe?g|gif|webp|avif|svg)$/i;
/** Fewer are found as quickly in the list. */
const MANY = 6;
export const isPicture = (entry: Entry) =>
  NAMES.test(entry.name) && (entry.kind === 'file' || entry.kind === 'program');

/** Whether a directory is mostly pictures, so that seeing them says more than their names. */
export function hasManyPictures(entries: readonly Entry[]): boolean {
  if (entries.length < MANY) return false;
  const pictures = entries.filter(isPicture).length;
  return pictures >= MANY && pictures * 2 > entries.length;
}
