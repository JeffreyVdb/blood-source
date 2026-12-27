import { createSignal } from 'solid-js';

/** Words are British, wherever somebody is. The day and the hour are those of their clock. */
const words = new Intl.RelativeTimeFormat('en-GB');
/** 'Yesterday' is clear. 'Last year' could be eleven months or two years. */
const days = new Intl.RelativeTimeFormat('en-GB', { numeric: 'auto' });
const complete = new Intl.DateTimeFormat('en-GB', { dateStyle: 'full', timeStyle: 'long' });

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

/** One clock for all times on a page. */
const [now, setNow] = createSignal(Date.now());
setInterval(() => document.visibilityState === 'visible' && setNow(Date.now()), 60_000);

/** How long ago something was, or how far away: '3 days ago', 'yesterday', 'in 2 hours'. */
export function howLongAgo(at: number, from: number): string {
  const seconds = Math.round((at - from) / 1000);
  for (const [unit, length] of UNITS) {
    if (Math.abs(seconds) < length) continue;
    return (unit === 'day' ? days : words).format(Math.trunc(seconds / length), unit);
  }
  return seconds > 0 ? 'in a moment' : 'just now';
}

/** A time from the server (RFC 3339), with the full date when the pointer rests on it. */
export function Time(props: { at: string }) {
  const time = () => Date.parse(props.at);
  return (
    <time datetime={props.at} title={full(time())}>
      {Number.isNaN(time()) ? 'Unknown' : howLongAgo(time(), now())}
    </time>
  );
}

const full = (time: number) => (Number.isNaN(time) ? undefined : complete.format(time));
