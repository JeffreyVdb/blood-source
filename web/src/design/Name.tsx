/**
 * Names that somebody else chose: of branches, workflows, jobs, steps, runners and files. They must not change
 * what stands around them, so everything that Actions shows of them goes through here. Addresses, and what is
 * sent, keep the name as it is.
 */

/** What the server replaces in logs too, `is_hazard` of server/src/system/text.blood: controls and marks for the direction. */
const HAZARDS = /[\u0080-\u009f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]/g;
/** Hebrew, Arabic and all others that are written from right to left. */
const RIGHT_TO_LEFT =
  /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc\u{10800}-\u{10fff}\u{1e800}-\u{1efff}]/u;

/** A name that stands alone, as in an option or a hint. */
export const shown = (name: string) => name.replace(HAZARDS, '\ufffd');

/** A name in the middle of a text without markup, such as a label for screen readers or a title. */
export function inText(name: string): string {
  const safe = shown(name);
  return RIGHT_TO_LEFT.test(safe) ? `\u2068${safe}\u2069` : safe;
}

/** A name in the page. */
export function Name(props: { of: string }) {
  return <bdi>{shown(props.of)}</bdi>;
}
