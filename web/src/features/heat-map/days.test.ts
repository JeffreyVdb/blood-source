import { describe, expect, it } from 'vitest';
import type { Activity } from '../../api/shapes-people';
import { byMonth, daysOf, levelOf, monthsOf, step, stepWords, summary } from './days';

const activity = (from: string, to: string, days: [string, number][] = []): Activity => ({
  from,
  to,
  year: null,
  days: days.map(([date, commits]) => ({ date, commits })),
  total: days.reduce((sum, day) => sum + day[1], 0),
  longest_streak: null,
  years: [],
});

describe('the days of a heat map', () => {
  it('has each day once, Monday first, also over a change of the clock and a leap day', () => {
    const days = daysOf(activity('2023-12-25', '2024-12-31', [['2024-02-29', 3]]), 'one');
    expect(days).toHaveLength(373);
    expect(new Set(days.map((day) => day.date)).size).toBe(373);
    expect(days[0]).toMatchObject({ date: '2023-12-25', week: 0, weekday: 0 });
    expect(days.at(-1)).toMatchObject({ date: '2024-12-31', week: 53, weekday: 1 });
    expect(days.find((day) => day.commits > 0)).toMatchObject({ date: '2024-02-29', level: 2 });
  });

  it('begins in the row of its weekday', () => {
    // 1 January 2026 is a Thursday.
    const days = daysOf(activity('2026-01-01', '2026-12-31'), 'one');
    expect(days[0]).toMatchObject({ week: 0, weekday: 3 });
    expect(days[4]).toMatchObject({ date: '2026-01-05', week: 1, weekday: 0 });
  });

  it('means the same by a level, whatever else there is', () => {
    expect([0, 1, 2, 4, 5, 9, 10, 24, 25, 9999].map((n) => levelOf(n, 'one'))).toEqual([
      0, 1, 2, 2, 3, 3, 4, 4, 5, 5,
    ]);
    expect(stepWords('one')).toEqual(['1', '2–4', '5–9', '10–24', '25+']);
    expect(stepWords('many')).toEqual(['1–4', '5–19', '20–49', '50–199', '200+']);
  });

  it('names the months where they begin, and never two in the same place', () => {
    for (const from of ['2025-12-22', '2025-12-29', '2025-10-27', '2026-01-01']) {
      const days = daysOf(activity(from, '2026-12-27'), 'one');
      const months = monthsOf(days);
      const weeks = months.map((month) => month.week);
      expect(weeks.slice(1).every((week, at) => week - (weeks[at] ?? 0) >= 3)).toBe(true);
      expect(months.length).toBeGreaterThanOrEqual(12);
    }
  });

  it('goes by day and week, and never out of the period', () => {
    expect(step(10, 'ArrowDown', 100)).toBe(11);
    expect(step(10, 'ArrowLeft', 100)).toBe(3);
    expect(step(3, 'ArrowLeft', 100)).toBe(3);
    expect(step(99, 'ArrowRight', 100)).toBe(99);
    expect(step(50, 'Home', 100)).toBe(0);
    expect(step(50, 'End', 100)).toBe(99);
    expect(step(50, 'a', 100)).toBeUndefined();
  });

  it('says it in words', () => {
    const some = activity('2026-01-01', '2026-12-27', [
      ['2026-03-01', 1],
      ['2026-03-02', 1200],
      ['2026-05-02', 2],
    ]);
    expect(summary(some)).toBe('1,203 commits in the last 12 months.');
    some.longest_streak = { days: 2, from: '2026-03-01', to: '2026-03-02' };
    some.year = 2026;
    expect(summary(some)).toBe(
      '1,203 commits in 2026. Longest streak: 2 days, from 1 March to 2 March 2026.',
    );
    expect(summary(activity('2026-01-01', '2026-01-02'))).toBe('No commits in the last 12 months.');
    expect(byMonth(some)).toMatchObject([
      { words: 'May 2026', commits: 2, days: 1 },
      { words: 'March 2026', commits: 1201, days: 2, most: { date: '2026-03-02', commits: 1200 } },
    ]);
  });
});
