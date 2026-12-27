import * as t from '#texts/commits';
import { fullDate } from '../../app/language';
import type { CommitRow } from '../../api/shapes-history';

export interface Day {
  id: string;
  words: string;
  rows: CommitRow[];
}

/** Commits that follow each other and are of the same day, by the clock of whoever looks. */
export function byDay(rows: readonly CommitRow[]): Day[] {
  const days: Day[] = [];
  let last = '';
  for (const row of rows) {
    const date = new Date(row.committed_at);
    const day = Number.isNaN(date.getTime()) ? t.unknownDay : fullDate(date);
    // The clocks of people differ, so a day can come more than once.
    if (day !== last) days.push({ id: row.id, words: day, rows: [] });
    last = day;
    days.at(-1)?.rows.push(row);
  }
  return days;
}
