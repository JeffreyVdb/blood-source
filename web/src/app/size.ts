import * as t from '#texts/sizes';
import { number, withOneDigit } from './language';

/** Sizes as people say them, in units of 1,000. */
export function sizeInWords(bytes: number): string {
  if (bytes < 1000) return t.bytes({ count: bytes });
  const units = [t.kilobytes, t.megabytes, t.gigabytes, t.terabytes];
  let value = bytes / 1000;
  let unit = 0;
  while (value >= 999.5 && unit < units.length - 1) {
    value /= 1000;
    unit += 1;
  }
  const size = value < 10 ? withOneDigit(value) : number(Math.round(value));
  return (units[unit] ?? t.terabytes)({ size });
}
