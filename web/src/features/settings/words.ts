import type { ApiError } from '../../api/client';
import type { Wrong } from '../../app/form';

/** For `explain`: what the server refuses because of what somebody typed belongs to that field. */
export const belongsTo =
  <Field extends string>(field: Field) =>
  (error: ApiError): Wrong<Field> | undefined =>
    [400, 409, 422].includes(error.status) ? { at: field, text: error.message } : undefined;

const UNITS = ['bytes', 'KiB', 'MiB', 'GiB', 'TiB'];

/** 1234567 → '1.2 MiB' */
export function sizeInWords(bytes: number): string {
  let size = bytes;
  let unit = 0;
  while (size >= 1024 && unit < UNITS.length - 1) {
    size /= 1024;
    unit += 1;
  }
  const digits = unit === 0 || size >= 100 ? 0 : 1;
  return `${size.toLocaleString('en-GB', { maximumFractionDigits: digits })} ${UNITS[unit]}`;
}

/** The server measures a repository when it tidies it up, so after a push there may be no size yet. */
export const measuredInWords = (bytes: number) =>
  bytes > 0 ? sizeInWords(bytes) : 'Not measured yet';

const day = new Intl.DateTimeFormat('en-GB', { dateStyle: 'long' });

/** '3 March 2026', in the clock of the browser. */
export const dayInWords = (at: string) => day.format(Date.parse(at));

/** `2 people`, `1 person`. */
export const counted = (count: number, one: string, many = `${one}s`) =>
  `${count.toLocaleString('en-GB')} ${count === 1 ? one : many}`;

/** What a browser calls itself, in words that people know. */
export function browserInWords(agent: string): string {
  const browser = /\b(?:Edg|EdgA|EdgiOS)\//.test(agent)
    ? 'Edge'
    : /\b(?:OPR|Opera)\//.test(agent)
      ? 'Opera'
      : /\b(?:Firefox|FxiOS)\//.test(agent)
        ? 'Firefox'
        : /\b(?:Chrome|CriOS|Chromium)\//.test(agent)
          ? 'Chrome'
          : /\bVersion\/.*Safari\//.test(agent)
            ? 'Safari'
            : undefined;
  const system = /\b(?:iPhone|iPad)\b/.test(agent)
    ? 'iOS'
    : /\bAndroid\b/.test(agent)
      ? 'Android'
      : /\bWindows\b/.test(agent)
        ? 'Windows'
        : /\bMac OS X\b/.test(agent)
          ? 'macOS'
          : /\bLinux\b/.test(agent)
            ? 'Linux'
            : undefined;
  if (!browser) return agent.trim() ? agent : 'An unknown program';
  return system ? `${browser} on ${system}` : browser;
}
