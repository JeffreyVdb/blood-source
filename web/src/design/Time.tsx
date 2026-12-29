import { createSignal } from 'solid-js';
import * as t from '#texts/common';
import { distance, fullTime } from '../app/language';

const MINUTE = 60;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ['year', 365 * DAY],
  ['month', 30 * DAY],
  ['week', 7 * DAY],
  ['day', DAY],
  ['hour', HOUR],
  ['minute', MINUTE],
];

/** One clock for all times on a page. What comes between two of its strokes has the time of its own. */
const [now, setNow] = createSignal(Date.now());
setInterval(() => document.visibilityState === 'visible' && setNow(Date.now()), 60_000);

/** How long ago something was, or how far away: '3 days ago', 'yesterday', 'in 2 hours'. */
export function howLongAgo(at: number, from: number): string {
  const seconds = Math.round((at - from) / 1000);
  for (const [unit, length] of UNITS) {
    if (Math.abs(seconds) < length) continue;
    return distance(Math.trunc(seconds / length), unit);
  }
  return seconds > 0 ? t.inAMoment : t.justNow;
}

/** A time from the server (RFC 3339), with the full date when the pointer rests on it. */
export function Time(props: { at: string }) {
  const time = () => Date.parse(props.at);
  return (
    <time datetime={props.at} title={full(time())}>
      {Number.isNaN(time()) ? t.unknownTime : howLongAgo(time(), Math.max(now(), Date.now()))}
    </time>
  );
}

const full = (time: number) => (Number.isNaN(time) ? undefined : fullTime(time));
