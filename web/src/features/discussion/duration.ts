/** The longest that the server takes for one entry or an estimate: 366 days. */
export const MOST_SECONDS = 31_622_400;

const UNITS: Record<string, number> = { h: 3600, m: 60, s: 1 };

/**
 * Reads how long something took, in seconds: `1h 30m`, `45m`, `1.5 h` or `1:30`. A number alone could be
 * minutes or hours, so it is refused, like nothing and what is too long.
 */
export function readDuration(text: string): number | undefined {
  const typed = text.trim().toLowerCase().replaceAll(',', '.');
  const clock = /^(\d{1,5}):([0-5]\d)$/.exec(typed);
  if (clock) return kept(Number(clock[1]) * 3600 + Number(clock[2]) * 60);
  if (!/^(?:\d{1,8}(?:\.\d{1,3})?\s*[hms][a-z]*\s*)+$/.test(typed)) return undefined;
  let seconds = 0;
  let last = Infinity;
  for (const [, count, word] of typed.matchAll(/(\d+(?:\.\d+)?)\s*([a-z]+)/g)) {
    if (!/^(?:h|hrs?|hours?|m|mins?|minutes?|s|secs?|seconds?)$/.test(word!)) return undefined;
    const unit = UNITS[word![0]!]!;
    // `5m 1h` or `1h 2h` is more likely a slip than meant.
    if (unit >= last) return undefined;
    last = unit;
    seconds += Number(count) * unit;
  }
  return kept(seconds);
}

const kept = (seconds: number) => {
  const whole = Math.round(seconds);
  return whole >= 1 && whole <= MOST_SECONDS ? whole : undefined;
};

/** The same as somebody would type it: `1h 30m`. */
export function typedDuration(seconds: number): string {
  const parts: [number, string][] = [
    [Math.floor(seconds / 3600), 'h'],
    [Math.floor(seconds / 60) % 60, 'm'],
    [seconds % 60, 's'],
  ];
  return parts
    .filter(([count]) => count > 0)
    .map(([count, unit]) => `${count}${unit}`)
    .join(' ');
}
