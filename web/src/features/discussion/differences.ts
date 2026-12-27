/**
 * What differs between two texts of people, line by line. The server compares commits. This is for
 * the few lines of an issue or a comment, which the browser has already.
 */

export interface Line {
  kind: 'same' | 'added' | 'removed';
  text: string;
}

/** With more pairs of lines than this, what differs in the middle is shown as one block. */
const MOST_PAIRS = 4_000_000;

export function differences(before: string, after: string): Line[] {
  const [a, b] = [split(before), split(after)];
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start += 1;
  let end = 0;
  while (
    end < a.length - start &&
    end < b.length - start &&
    a[a.length - 1 - end] === b[b.length - 1 - end]
  )
    end += 1;
  const line = (kind: Line['kind']) => (text: string) => ({ kind, text });
  return [
    ...a.slice(0, start).map(line('same')),
    ...middle(a.slice(start, a.length - end), b.slice(start, b.length - end)),
    ...a.slice(a.length - end).map(line('same')),
  ];
}

const split = (text: string) => (text ? text.replace(/\r\n?/g, '\n').split('\n') : []);

/** The longest row of lines that both have, in a table of all pairs. */
function middle(a: string[], b: string[]): Line[] {
  const all = (kind: Line['kind'], lines: string[]) => lines.map((text) => ({ kind, text }));
  if (!a.length || !b.length || a.length * b.length > MOST_PAIRS)
    return [...all('removed', a), ...all('added', b)];
  const width = b.length + 1;
  const long = new Uint32Array((a.length + 1) * width);
  const at = (i: number, j: number) => long[i * width + j] ?? 0;
  for (let i = a.length - 1; i >= 0; i -= 1)
    for (let j = b.length - 1; j >= 0; j -= 1)
      long[i * width + j] =
        a[i] === b[j] ? at(i + 1, j + 1) + 1 : Math.max(at(i + 1, j), at(i, j + 1));
  const lines: Line[] = [];
  let [i, j] = [0, 0];
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      lines.push({ kind: 'same', text: a[i]! });
      i += 1;
      j += 1;
    } else if (at(i + 1, j) >= at(i, j + 1)) {
      lines.push({ kind: 'removed', text: a[i]! });
      i += 1;
    } else {
      lines.push({ kind: 'added', text: b[j]! });
      j += 1;
    }
  }
  return [...lines, ...all('removed', a.slice(i)), ...all('added', b.slice(j))];
}

/** Rows of the same lines that are long become a number: how many are left out. */
export function shortened(lines: Line[], around = 3): (Line | number)[] {
  const near = lines.map(() => false);
  lines.forEach((line, at) => {
    if (line.kind === 'same') return;
    for (let i = Math.max(0, at - around); i <= Math.min(lines.length - 1, at + around); i += 1)
      near[i] = true;
  });
  const out: (Line | number)[] = [];
  lines.forEach((line, at) => {
    const last = out.at(-1);
    if (near[at]) out.push(line);
    else if (typeof last === 'number') out[out.length - 1] = last + 1;
    else out.push(1);
  });
  // One line takes as much room as the words that it is left out.
  return out.flatMap((part, at) => {
    if (part !== 1) return [part];
    const before = out
      .slice(0, at)
      .reduce<number>((n, p) => n + (typeof p === 'number' ? p : 1), 0);
    return [lines[before]!];
  });
}
