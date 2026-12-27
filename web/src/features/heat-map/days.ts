import * as t from '#texts/heat-map';
import type { Activity } from '../../api/shapes-people';
import { calendar } from '../../app/language';

/** The days of a heat map: where each one lies, how much was done, and what to call it. */

/**
 * How many commits a day needs for each of the five levels. The steps are fixed, not taken from
 * the numbers of the period: a level then means the same for everybody, in every year, and for
 * each viewer, who may see more or fewer repositories. They grow by a factor, because one commit
 * more says much on a quiet day and little on a busy one. An organisation has many people.
 */
export const STEPS = {
  one: [1, 2, 5, 10, 25],
  many: [1, 5, 20, 50, 200],
} as const;
export type Scale = keyof typeof STEPS;

/** 0 for a day without commits, then 1 to 5. */
export const levelOf = (commits: number, scale: Scale): number =>
  STEPS[scale].filter((least) => commits >= least).length;

/** '1', '2–4' and so on, up to '25+'. */
export function stepWords(scale: Scale): string[] {
  const steps = STEPS[scale];
  return steps.map((least, at) => {
    const next = steps[at + 1];
    if (next === undefined) return `${least}+`;
    return next - 1 === least ? `${least}` : `${least}–${next - 1}`;
  });
}

export interface Day {
  date: string;
  commits: number;
  level: number;
  /** Which column, from 0. */
  week: number;
  /** Which row: Monday is 0. */
  weekday: number;
}

const DAY_MS = 86_400_000;
/** A date without a time is a day everywhere, so it is counted in UTC. */
const parse = (date: string) => Date.parse(`${date}T00:00:00Z`);
const dateOf = (time: number) => new Date(time).toISOString().slice(0, 10);
const weekdayOf = (time: number) => (new Date(time).getUTCDay() + 6) % 7;

/** Every day of the period, the oldest first. */
export function daysOf(activity: Activity, scale: Scale): Day[] {
  const from = parse(activity.from);
  const to = parse(activity.to);
  const commits = new Map(activity.days.map((day) => [day.date, day.commits]));
  const first = weekdayOf(from);
  const days: Day[] = [];
  for (let time = from, at = first; time <= to; time += DAY_MS, at += 1) {
    const date = dateOf(time);
    const count = commits.get(date) ?? 0;
    days.push({
      date,
      commits: count,
      level: levelOf(count, scale),
      week: Math.floor(at / 7),
      weekday: at % 7,
    });
  }
  return days;
}

/** 5 January 1970 was a Monday. */
export const weekdays = (): { words: string; short: string }[] =>
  Array.from({ length: 7 }, (_, at) => {
    const time = (4 + at) * DAY_MS;
    return { words: calendar.weekday(time), short: calendar.shortWeekday(time) };
  });

/** 'Sunday 1 March 2026' */
export const dayInFull = (date: string) => calendar.full(parse(date)).replace(',', '');
/** '1 March 2026' */
export const dayPlain = (date: string) => calendar.long(parse(date));

/** Where the names of the months go. One without room before the next is left out. */
export function monthsOf(days: Day[]): { words: string; week: number }[] {
  const months: { words: string; week: number }[] = [];
  let last = '';
  for (const day of days) {
    const month = day.date.slice(0, 7);
    if (month === last) continue;
    last = month;
    // A month that begins within a week is named at the next column, where its days are most.
    const week = day.weekday === 0 || months.length === 0 ? day.week : day.week + 1;
    if (months.length === 1 && week - (months[0]?.week ?? 0) < 3) months.pop();
    months.push({ words: calendar.month(parse(day.date)), week });
  }
  const end = days.at(-1)?.week ?? 0;
  return months.filter((month) => month.week <= end - 1);
}

export interface Month {
  month: string;
  words: string;
  commits: number;
  days: number;
  most?: { date: string; commits: number };
}

/** The same in numbers, a row for each month with commits, the latest first. */
export function byMonth(activity: Activity): Month[] {
  const months = new Map<string, Month>();
  for (const { date, commits } of activity.days) {
    const key = date.slice(0, 7);
    const now = months.get(key) ?? {
      month: key,
      words: calendar.monthAndYear(parse(date)),
      commits: 0,
      days: 0,
    };
    now.commits += commits;
    now.days += 1;
    if (commits > (now.most?.commits ?? 0)) now.most = { date, commits };
    months.set(key, now);
  }
  return [...months.values()].reverse();
}

export const commitsInWords = (count: number) => (count === 0 ? t.noCommits : t.commits({ count }));

/** What a screen reader says at a day. */
export const dayInWords = ({ date, commits }: Pick<Day, 'date' | 'commits'>) => {
  const day = dayInFull(date);
  return commits === 0 ? t.dayNone({ day }) : t.day({ day, count: commits });
};

function totalInWords({ total: count, year }: Activity): string {
  if (!year) return count === 0 ? t.noneInLastYear : t.inLastYear({ count });
  return count === 0
    ? t.noneInYear({ year: String(year) })
    : t.inYear({ count, year: String(year) });
}

/** The heading of the map in a sentence or two. */
export function summary(activity: Activity): string {
  const streak = activity.longest_streak;
  const total = totalInWords(activity);
  if (!streak || streak.days < 2) return total;
  const isOneYear = streak.from.slice(0, 4) === streak.to.slice(0, 4);
  const from = isOneYear ? calendar.dayAndMonth(parse(streak.from)) : dayPlain(streak.from);
  return `${total} ${t.streak({ count: streak.days, from, to: dayPlain(streak.to) })}`;
}

/** The day that an arrow key leads to. Days outside the period are never reached. */
export function step(at: number, key: string, count: number): number | undefined {
  const to = {
    ArrowUp: at - 1,
    ArrowDown: at + 1,
    ArrowLeft: at - 7,
    ArrowRight: at + 7,
    Home: 0,
    End: count - 1,
  }[key];
  if (to === undefined) return undefined;
  return to < 0 || to >= count ? at : to;
}
