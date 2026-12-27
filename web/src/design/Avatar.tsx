import type { Someone } from '../api/shapes';
import { Icon } from './Icon';

/** How many forms and colours of cells there are in ui/blood.css. */
const CELLS = 6;
const INKS = 5;

/** The same for the same name, everywhere and always. FNV-1a, 32 bits. */
export function hash(name: string): number {
  let sum = 0x811c9dc5;
  for (const char of name.toLowerCase()) {
    sum = Math.imul(sum ^ (char.codePointAt(0) ?? 0), 0x01000193) >>> 0;
  }
  return sum;
}

/** The first letters of the first and last word, or one letter of a single word. */
export function initials(name: string): string {
  const all = name.split(/[\s._-]+/).filter(Boolean);
  const first = (word?: string) => [...(word ?? '')][0]?.toUpperCase() ?? '';
  return all.length > 1 ? first(all[0]) + first(all.at(-1)) : first(all[0]);
}

/**
 * Somebody as a cell with their initials: there are no pictures of people. Colour and form come
 * from the account, so they stay when somebody changes their full name. The name has to be
 * beside it: a screen reader does not see the cell.
 */
export function Avatar(props: {
  /** The name of the account, or of the author when they have none here. */
  account: string;
  /** What the initials come from. */
  name?: string;
  agent?: boolean;
  large?: boolean;
}) {
  const number = () => hash(props.account);
  return (
    <span
      class={[
        'cell',
        `shape-${number() % CELLS}`,
        `ink-${Math.floor(number() / CELLS) % INKS}`,
        { large: props.large, robot: props.agent },
      ]}
      aria-hidden="true"
      // Drawn by the style sheet, so that nobody selects or copies them with the name.
      data-initials={props.agent ? undefined : initials(props.name || props.account)}
    >
      {props.agent ? <Icon name="agent" /> : null}
    </span>
  );
}

/** An author with their cell. The name leads to the account if they have one here. */
export function Author(props: { of: Someone }) {
  return (
    <span class="author">
      <Avatar
        account={props.of.account ?? props.of.name}
        name={props.of.name}
        agent={props.of.agent}
      />
      {props.of.account ? (
        <a href={`/${encodeURIComponent(props.of.account)}`}>{props.of.name}</a>
      ) : (
        <span>{props.of.name}</span>
      )}
    </span>
  );
}
