import type { TimelineEntry } from '../../api/shapes-issues';

/** Changes that somebody makes one after the other, such as three labels, are one line. */
const TOGETHER = [
  ['labelled', 'unlabelled'],
  ['assigned', 'unassigned'],
  ['review-requested', 'review-unrequested'],
];
const WITHIN_MS = 60_000;

/** The entries of a timeline as they are shown: each alone, or some of one kind together. */
export function grouped(entries: TimelineEntry[]): TimelineEntry[][] {
  const groups: TimelineEntry[][] = [];
  for (const entry of entries) {
    const group = groups.at(-1);
    const first = group?.[0];
    if (group && first && belongs(first, entry)) group.push(entry);
    else groups.push([entry]);
  }
  return groups;
}

function belongs(first: TimelineEntry, entry: TimelineEntry): boolean {
  return (
    TOGETHER.some((kinds) => kinds.includes(first.kind) && kinds.includes(entry.kind)) &&
    first.actor.account !== null &&
    first.actor.account === entry.actor.account &&
    Date.parse(entry.at) - Date.parse(first.at) < WITHIN_MS
  );
}

/** What is left of changes that undo each other: a label that came and went did nothing. */
export function outcome(
  group: TimelineEntry[],
  added: string,
  keyOf: (entry: TimelineEntry) => unknown,
): { added: TimelineEntry[]; removed: TimelineEntry[] } {
  const last = new Map<unknown, { entry: TimelineEntry; count: number }>();
  for (const entry of group) {
    const key = keyOf(entry);
    last.set(key, { entry, count: (last.get(key)?.count ?? 0) + 1 });
  }
  // An even number of changes ends where it began. If all do, they are shown as they were.
  let left = [...last.values()].filter(({ count }) => count % 2 === 1).map(({ entry }) => entry);
  if (left.length === 0) left = group;
  return {
    added: left.filter(({ kind }) => kind === added),
    removed: left.filter(({ kind }) => kind !== added),
  };
}

/** A part of the timeline that did not come, or the entries of those that follow each other. */
export type Stretch =
  | { kind: 'entries'; first: number; items: TimelineEntry[] }
  | { kind: 'gap'; from: number; to: number; count: number };

/** The parts in their order, with the gaps between them. */
export function stretches(
  parts: { part: number; items: TimelineEntry[] }[],
  size: number,
): Stretch[] {
  const out: Stretch[] = [];
  let next = 1;
  for (const { part, items } of parts) {
    const last = out.at(-1);
    if (part > next) {
      out.push({ kind: 'gap', from: next, to: part - 1, count: (part - next) * size });
      out.push({ kind: 'entries', first: part, items });
    } else if (last?.kind === 'entries') last.items = [...last.items, ...items];
    else out.push({ kind: 'entries', first: part, items });
    next = part + 1;
  }
  return out;
}

/** The server gives this many parts at a time, with the first and the last one. */
const MOST_PARTS = 20;

/** Which parts to ask for to see one more: `2,3,4` for the address. */
export function withPart(shown: number[], more: number, last: number): string {
  const wanted = [...new Set([...shown, more])]
    .filter((part) => part > 1 && part < last)
    .sort((a, b) => a - b);
  // Those next to the new one stay.
  while (wanted.length > MOST_PARTS - 2) {
    if (Math.abs(wanted[0]! - more) > Math.abs(wanted.at(-1)! - more)) wanted.shift();
    else wanted.pop();
  }
  return wanted.join(',');
}
