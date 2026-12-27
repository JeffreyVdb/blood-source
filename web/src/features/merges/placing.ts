import type { Talk } from '../../api/shapes-merges';
import { readPlace, writePlace, type Place } from '../diff/place';
import type { NotePlace } from '../diff/rows';
import { letterOf } from './addresses';

/** Lines of a file, on one side. */
export type Lines = Required<Place>;

/** After which line a conversation stands in the diff, or nothing if its lines are not there now. */
export const placeOf = ({ now, side }: Talk): (NotePlace & { path: string }) | undefined =>
  now ? { path: now.path, side: letterOf(side), line: now.last } : undefined;

const isAt = (a: NotePlace, b: NotePlace) => a.side === b.side && a.line === b.line;

/** All places of a file at which something stands, each once and in their order. */
export function placesIn(
  path: string,
  talks: readonly Talk[],
  writing: readonly Lines[],
): NotePlace[] {
  const all = [
    ...talks.flatMap((talk) => placeOf(talk) ?? []),
    ...writing.map(({ path, side, to }) => ({ path, side, line: to })),
  ].filter((place) => place.path === path);
  return all
    .filter((place, at) => all.findIndex((other) => isAt(other, place)) === at)
    .map(({ side, line }) => ({ side, line }))
    .toSorted((a, b) => a.line - b.line || (a.side < b.side ? -1 : 1));
}

export const talksAt = (path: string, place: NotePlace, talks: readonly Talk[]): Talk[] =>
  talks.filter((talk) => {
    const found = placeOf(talk);
    return found?.path === path && isAt(found, place);
  });

export const writingAt = (path: string, place: NotePlace, writing: readonly Lines[]): Lines[] =>
  writing.filter((one) => one.path === path && isAt({ side: one.side, line: one.to }, place));

/** Names lines for a draft, and finds them again: `src/pump.blood:R10-R12`. */
export const nameOfLines = (lines: Lines) => writePlace(lines).slice(1);
export function linesNamed(name: string): Lines | undefined {
  const { path, side, from, to } = readPlace(`#${name}`) ?? {};
  return path && side && from && to ? { path, side, from, to } : undefined;
}
