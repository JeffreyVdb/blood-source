import * as t from '#texts/mirrors';
import { duration } from '../../app/duration';

const HOUR = 3600;
const DAY = 24 * HOUR;
export const USUAL = '8h0m0s';

/** `8h0m0s` in seconds. */
export function secondsOf(interval: string): number {
  const [, h = 0, m = 0, s = 0] = /^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/.exec(interval) ?? [];
  return Number(h) * HOUR + Number(m) * 60 + Number(s);
}

const words = (seconds: number) =>
  ({
    0: t.neverByItself,
    [HOUR]: t.everyHour,
    [DAY]: t.everyDay,
    [7 * DAY]: t.everyWeek,
  })[seconds] ?? t.every({ time: duration(seconds) });

export const intervalInWords = (interval: string) => words(secondsOf(interval));

/** What to choose from, and besides what somebody set through the API. */
export function intervals(now: string) {
  const usual = ['10m0s', '1h0m0s', USUAL, '24h0m0s', '168h0m0s', '0s'];
  const isUsual = usual.some((one) => secondsOf(one) === secondsOf(now));
  return (isUsual ? usual : [now, ...usual]).map((value) => ({
    value: secondsOf(value) === secondsOf(now) ? now : value,
    words: intervalInWords(value),
  }));
}
