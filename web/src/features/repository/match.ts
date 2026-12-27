/** Finding a file by some letters of its path, in lists of up to 100,000 paths, as one types. */

/** A path that fits, and which of its characters the letters are, for marking them. */
export interface Match {
  path: string;
  at: number[];
}

export interface Paths {
  paths: string[];
  /** The same in lower case, made once. */
  low: string[];
}

export const preparePaths = (paths: string[]): Paths => ({
  paths,
  low: paths.map((path) => path.toLowerCase()),
});

/**
 * The best `most` paths that have all letters of `text` in this order. A blank separates parts
 * that may stand apart. Letters next to each other, at the start of a word and in the name of
 * the file count more, and short paths come before long ones.
 */
export function findPaths(list: Paths, text: string, most: number): Match[] {
  const letters = text.toLowerCase().replace(/\s+/g, '');
  if (!letters) return list.paths.slice(0, most).map((path) => ({ path, at: [] }));
  const best: { score: number; index: number }[] = [];
  for (let index = 0; index < list.low.length; index += 1) {
    const low = list.low[index] ?? '';
    const score = scoreOf(low, list.paths[index] ?? '', letters);
    if (score < 0) continue;
    const least = best.at(-1);
    if (best.length === most && least && score <= least.score) continue;
    let place = best.length;
    while (place > 0 && (best[place - 1]?.score ?? 0) < score) place -= 1;
    best.splice(place, 0, { score, index });
    if (best.length > most) best.pop();
  }
  return best.map(({ index }) => {
    const path = list.paths[index] ?? '';
    return { path, at: placesOf(list.low[index] ?? '', path, letters) };
  });
}

const SLASH = 47;

/** -1 when it does not fit. */
function scoreOf(low: string, path: string, letters: string): number {
  const name = low.lastIndexOf('/') + 1;
  // Most of what people type is a part of the name, or of the path, as it is.
  const inName = low.indexOf(letters, name);
  if (inName >= 0) {
    const whole = inName === name && low.length - name === letters.length ? 400 : 0;
    return 2000 + whole + startOf(path, inName) * 200 - (low.length - name) - low.length / 100;
  }
  const inPath = low.indexOf(letters);
  if (inPath >= 0) return 1500 + startOf(path, inPath) * 100 - low.length;

  // Backwards, so that the letters are found as near to the name as possible.
  let at = low.length;
  let score = 1000 - low.length;
  let before = -2;
  for (let letter = letters.length - 1; letter >= 0; letter -= 1) {
    at = low.lastIndexOf(letters[letter] ?? '', at - 1);
    if (at < 0) return -1;
    if (at === 0 && letter > 0) return -1;
    if (at + 1 === before) score += 12;
    if (startOf(path, at)) score += 10;
    if (at >= name) score += 6;
    before = at;
  }
  return Math.max(0, score);
}

/** 1 if a word begins there: after a sign, or with a capital after a small letter. */
function startOf(path: string, at: number): number {
  if (at === 0) return 1;
  const before = path.charCodeAt(at - 1);
  if (before === SLASH || before === 46 || before === 95 || before === 45 || before === 32)
    return 1;
  const own = path.charCodeAt(at);
  return own >= 65 && own <= 90 && before >= 97 && before <= 122 ? 1 : 0;
}

/** The same decisions as in `scoreOf`, for the few that are shown. */
function placesOf(low: string, path: string, letters: string): number[] {
  // Lower case can be longer than the original in a few scripts. Then nothing is marked.
  if (low.length !== path.length) return [];
  const name = low.lastIndexOf('/') + 1;
  const inName = low.indexOf(letters, name);
  const whole = inName >= 0 ? inName : low.indexOf(letters);
  if (whole >= 0) return Array.from(letters, (_, i) => whole + i).slice(0, letters.length);
  const places: number[] = [];
  let at = low.length;
  for (let letter = letters.length - 1; letter >= 0; letter -= 1) {
    at = low.lastIndexOf(letters[letter] ?? '', at - 1);
    places.push(at);
  }
  return places.reverse();
}
