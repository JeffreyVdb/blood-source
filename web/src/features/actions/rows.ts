/**
 * Which line of a log stands in which row, when some lines are folded away. A log can have a hundred
 * thousand lines, so nothing here has an entry for each. Lines count from 0, and ends are not included.
 */
export interface Lines {
  from: number;
  to: number;
}

/** A piece of a log with a heading that folds it: `##[group]` in its first line. */
export interface Group {
  /** The line of its heading. */
  head: number;
  /** Behind its last line, or as far as the log goes. */
  end: number;
  /** Its last line says that it ends, and says nothing else. */
  closed: boolean;
}

export const GROUP = '##[group]';
export const END_OF_GROUP = '##[endgroup]';

/** One line that begins or ends a group. */
export interface Mark {
  number: number;
  step: number;
  isEnd: boolean;
}

/**
 * What the marks between `from` and `to` say. A group in a group begins a new one, as on GitHub.
 * From `known` on nobody has looked for marks. A group that is still open there would fold all that follows, so it is none.
 */
export function groupsOf(marks: readonly Mark[], { from, to }: Lines, known = Infinity): Group[] {
  const groups: Group[] = [];
  let open: number | undefined;
  const close = (end: number, closed: boolean) => {
    if (open !== undefined) groups.push({ head: open, end, closed });
    open = undefined;
  };
  for (const mark of marks) {
    if (mark.number < from || mark.number >= to) continue;
    if (mark.isEnd) close(mark.number + 1, true);
    else {
      close(mark.number, false);
      open = mark.number;
    }
  }
  if (known >= to) close(to, false);
  return groups;
}

export class Rows {
  /** What is folded away: in order, apart from each other, inside the lines. */
  private readonly hidden: readonly Lines[];
  readonly length: number;

  constructor(
    readonly lines: Lines,
    hidden: readonly Lines[],
  ) {
    this.hidden = hidden.filter(({ from, to }) => to > from);
    const away = this.hidden.reduce((sum, { from, to }) => sum + to - from, 0);
    this.length = Math.max(0, lines.to - lines.from - away);
  }

  lineAt(row: number): number {
    let line = this.lines.from + row;
    for (const { from, to } of this.hidden) {
      if (from > line) break;
      line += to - from;
    }
    return line;
  }

  /** Nothing for a line that is folded away. */
  rowOf(line: number): number | undefined {
    if (line < this.lines.from || line >= this.lines.to) return undefined;
    let row = line - this.lines.from;
    for (const { from, to } of this.hidden) {
      if (from > line) break;
      if (line < to) return undefined;
      row -= to - from;
    }
    return row;
  }
}

/** The rows of a step. Of an open group only the line that ends it is away. */
export function rowsOf(lines: Lines, groups: readonly Group[], isOpen: (g: Group) => boolean) {
  return new Rows(
    lines,
    groups.map((group) => {
      if (!isOpen(group)) return { from: group.head + 1, to: group.end };
      return { from: group.closed ? group.end - 1 : group.end, to: group.end };
    }),
  );
}
