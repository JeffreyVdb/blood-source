/** The tree of a list of paths, apart from the page. It reads only the directories that are open. */

export interface Node {
  name: string;
  path: string;
  isDir: boolean;
}

/** A line of the tree on the screen. */
export interface Row extends Node {
  /** Which line it is, from 0. */
  at: number;
  /** From 1, as `aria-level` counts. */
  level: number;
  open: boolean;
  /** Its place among its neighbours, from 1, and how many those are. */
  place: number;
  among: number;
}

interface Part extends Node {
  /** Where its paths are in the list. Git's order keeps those of a directory together. */
  from: number;
  to: number;
}

export class PathTree {
  private readonly known = new Map<string, Part[]>();

  constructor(private readonly paths: readonly string[]) {}

  /** What the directories in `open` show, line by line, directories before files. */
  rows(open: ReadonlySet<string>): Row[] {
    const rows: Row[] = [];
    const add = (path: string, from: number, to: number, level: number) => {
      const parts = this.partsOf(path, from, to);
      parts.forEach((part, index) => {
        const isOpen = part.isDir && open.has(part.path);
        rows.push({
          name: part.name,
          path: part.path,
          isDir: part.isDir,
          at: rows.length,
          level,
          open: isOpen,
          place: index + 1,
          among: parts.length,
        });
        if (isOpen) add(part.path, part.from, part.to, level + 1);
      });
    };
    add('', 0, this.paths.length, 1);
    return rows;
  }

  private partsOf(path: string, from: number, to: number): Part[] {
    const before = this.known.get(path);
    if (before) return before;
    const start = path ? path.length + 1 : 0;
    const dirs: Part[] = [];
    const files: Part[] = [];
    for (let at = from; at < to;) {
      const whole = this.paths[at] ?? '';
      const slash = whole.indexOf('/', start);
      if (slash < 0) {
        files.push({ name: whole.slice(start), path: whole, isDir: false, from: at, to: at + 1 });
        at += 1;
        continue;
      }
      const end = this.endOf(whole.slice(0, slash + 1), at, to);
      const name = whole.slice(start, slash);
      dirs.push({ name, path: whole.slice(0, slash), isDir: true, from: at, to: end });
      at = end;
    }
    const parts = [...dirs, ...files];
    this.known.set(path, parts);
    return parts;
  }

  /** The first path after `at` that does not begin like this, in ever larger steps. */
  private endOf(start: string, at: number, to: number): number {
    const fits = (index: number) => this.paths[index]?.startsWith(start) ?? false;
    let step = 1;
    let last = at;
    while (last + step < to && fits(last + step)) {
      last += step;
      step *= 2;
    }
    let end = Math.min(to, last + step);
    while (last + 1 < end) {
      const middle = (last + end) >> 1;
      if (fits(middle)) last = middle;
      else end = middle;
    }
    return end;
  }
}

/** The directories above a path: `a` and `a/b` for `a/b/c`. */
export function above(path: string): string[] {
  const all: string[] = [];
  for (let at = path.indexOf('/'); at >= 0; at = path.indexOf('/', at + 1))
    all.push(path.slice(0, at));
  return all;
}

/** Where a key leads in the tree, as the ARIA pattern for trees has it. Nothing for other keys. */
export function moveTo(key: string, rows: readonly Row[], now: number): number | undefined {
  const row = rows[now];
  const last = rows.length - 1;
  switch (key) {
    case 'ArrowDown':
      return Math.min(last, now + 1);
    case 'ArrowUp':
      return Math.max(0, now - 1);
    case 'PageDown':
      return Math.min(last, now + 10);
    case 'PageUp':
      return Math.max(0, now - 10);
    case 'Home':
      return 0;
    case 'End':
      return last;
    case 'ArrowRight':
      return row?.open ? Math.min(last, now + 1) : now;
    case 'ArrowLeft': {
      if (!row) return now;
      for (let at = now; at >= 0; at -= 1) if ((rows[at]?.level ?? 0) < row.level) return at;
      return now;
    }
  }
  return undefined;
}

/** The next line that begins with these letters. One letter goes on from the line after. */
export function typedTo(letters: string, rows: readonly Row[], now: number): number | undefined {
  const start = letters.toLowerCase();
  const from = letters.length === 1 ? now + 1 : now;
  for (let step = 0; step < rows.length; step += 1) {
    const at = (Math.max(0, from) + step) % rows.length;
    if (rows[at]?.name.toLowerCase().startsWith(start)) return at;
  }
  return undefined;
}
