/** How old a line is, in steps that mean the same in every file. 0 is the newest. */
export const AGES = ['Under a month', 'Under 6 months', 'Under a year', 'Under 3 years', 'Older'];
const DAY = 86_400_000;
const STEPS = [30, 182, 365, 3 * 365];

export function ageOf(at: string, now: number): number {
  const days = (now - Date.parse(at)) / DAY;
  const step = STEPS.findIndex((most) => days < most);
  return step < 0 ? AGES.length - 1 : step;
}
