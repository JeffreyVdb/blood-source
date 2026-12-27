/** Sizes as people say them, in units of 1,000. */
export function sizeInWords(bytes: number): string {
  if (bytes < 1000) return bytes === 1 ? '1 byte' : `${bytes} bytes`;
  const units = ['KB', 'MB', 'GB'];
  let value = bytes / 1000;
  let unit = 0;
  while (value >= 999.5 && unit < units.length - 1) {
    value /= 1000;
    unit += 1;
  }
  return `${value < 10 ? value.toFixed(1) : value.toFixed(0)} ${units[unit]}`;
}

/** How old a line is, in steps that mean the same in every file. 0 is the newest. */
export const AGES = ['Under a month', 'Under 6 months', 'Under a year', 'Under 3 years', 'Older'];
const DAY = 86_400_000;
const STEPS = [30, 182, 365, 3 * 365];

export function ageOf(at: string, now: number): number {
  const days = (now - Date.parse(at)) / DAY;
  const step = STEPS.findIndex((most) => days < most);
  return step < 0 ? AGES.length - 1 : step;
}
