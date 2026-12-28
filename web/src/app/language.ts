import { DIRECTION, LANGUAGE } from '#texts/language';

/**
 * The language of the interface, and everything that is written in its way: numbers and dates. No
 * other file names a language or uses `Intl` or `toLocaleString`, and the linter says so. The day
 * and the hour are those of the clock of whoever looks.
 */

/** Says on the document which language it is in, and in which direction it is written. */
export function setDocumentLanguage(root: HTMLElement = document.documentElement): void {
  root.lang = LANGUAGE;
  root.dir = DIRECTION;
}

/** Whether lines begin at the right, as in Arabic. */
export const isRightToLeft = () => document.documentElement.dir === 'rtl';

/** Makes something when it is first needed: a format costs time, and few pages need them all. */
function later<T>(make: () => T): () => T {
  let made: T | undefined;
  return () => (made ??= make());
}

const plain = later(() => new Intl.NumberFormat(LANGUAGE));
/** '1,234' */
export const number = (value: number) => plain().format(value);

const oneDigit = later(
  () => new Intl.NumberFormat(LANGUAGE, { minimumFractionDigits: 1, maximumFractionDigits: 1 }),
);
/** '1.5', always with one digit after the point. */
export const withOneDigit = (value: number) => oneDigit().format(value);

const moment = (options: Intl.DateTimeFormatOptions) => {
  const format = later(() => new Intl.DateTimeFormat(LANGUAGE, options));
  return (at: number | Date) => format().format(at);
};
/** '1 March 2026' */
export const dateInWords = moment({ dateStyle: 'long' });
/** 'Sunday, 1 March 2026' */
export const fullDate = moment({ dateStyle: 'full' });
/** '1 March 2026 at 13:05' */
export const dateAndMinute = moment({ dateStyle: 'long', timeStyle: 'short' });
/** 'Sunday, 1 March 2026 at 13:05:00 CET' */
export const fullTime = moment({ dateStyle: 'full', timeStyle: 'long' });

/** For days that have no time, and are counted in UTC. */
export const calendar = {
  /** 'Sunday, 1 March 2026' */
  full: moment({ dateStyle: 'full', timeZone: 'UTC' }),
  /** '1 March 2026' */
  long: moment({ dateStyle: 'long', timeZone: 'UTC' }),
  /** 'Mar' */
  month: moment({ month: 'short', timeZone: 'UTC' }),
  /** 'March 2026' */
  monthAndYear: moment({ month: 'long', year: 'numeric', timeZone: 'UTC' }),
  /** '1 March' */
  dayAndMonth: moment({ day: 'numeric', month: 'long', timeZone: 'UTC' }),
  /** 'Sunday' */
  weekday: moment({ weekday: 'long', timeZone: 'UTC' }),
  /** 'Sun' */
  shortWeekday: moment({ weekday: 'short', timeZone: 'UTC' }),
};

const relative = later(() => new Intl.RelativeTimeFormat(LANGUAGE));
/** 'Yesterday' is clear. 'Last year' could be eleven months or two years. */
const relativeDay = later(() => new Intl.RelativeTimeFormat(LANGUAGE, { numeric: 'auto' }));
/** '3 weeks ago', 'yesterday', 'in 2 hours' */
export const distance = (count: number, unit: Intl.RelativeTimeFormatUnit) =>
  (unit === 'day' ? relativeDay() : relative()).format(count, unit);

const unit = (unit: string) =>
  later(() => new Intl.NumberFormat(LANGUAGE, { style: 'unit', unit, unitDisplay: 'short' }));
const [hours, minutes, seconds] = [unit('hour'), unit('minute'), unit('second')];
const together = later(() => new Intl.ListFormat(LANGUAGE, { type: 'unit', style: 'narrow' }));
/** '1 hr 5 mins'. Seconds only count while there is no hour. */
export const duration = (length: number) => {
  const [h, m, s] = [Math.floor(length / 3600), Math.floor(length / 60) % 60, length % 60];
  const parts = [
    ...(h > 0 ? [hours().format(h)] : []),
    ...(m > 0 ? [minutes().format(m)] : []),
    ...(h === 0 && (s > 0 || m === 0) ? [seconds().format(s)] : []),
  ];
  return together().format(parts);
};

const all = later(() => new Intl.ListFormat(LANGUAGE));
/** 'ISC, MIT and Zlib', in a sentence. */
export const listInWords = (names: string[]) => all().format(names);
const units = later(() => new Intl.ListFormat(LANGUAGE, { type: 'unit', style: 'short' }));
/** 'ISC, MIT, Zlib', for names that stand alone. */
export const list = (names: string[]) => units().format(names);

const plurals = later(() => new Intl.PluralRules(LANGUAGE));
/** Which plural form a number takes. Only for the modules that scripts/pack-i18n makes. */
export const form = (count: number) => plurals().select(count);

/** What a text can have in it. A number is written in the way of the language. */
export type Value = string | number;
/** Only for the modules that scripts/pack-i18n makes. */
export const say = (value: Value) => (typeof value === 'number' ? number(value) : value);
