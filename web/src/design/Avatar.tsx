import { Show } from 'solid-js';
import type { Someone } from '../api/shapes';
import { avatarOf } from '../app/avatars';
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
 * Somebody as a cell, with their picture in it or else their initials. Colour and form come
 * from the account, so they stay when somebody changes their full name. An agent always has the
 * sign of one. The name has to be beside it: a screen reader does not see the cell.
 */
export function Avatar(props: {
  /** The name of the account. Nothing for authors who have none here: they never get the picture of an account that has their name. */
  account?: string | null;
  /** What the initials come from. */
  name?: string;
  agent?: boolean;
  /** Avatar version when already resolved (`""` means none; `undefined` asks `/avatars`). */
  avatar?: string;
  large?: boolean;
}) {
  const number = () => hash(props.account ?? props.name ?? '');
  const picture = () => {
    if (props.agent || !props.account) return undefined;
    if (props.avatar !== undefined) {
      return props.avatar
        ? `/avatars/${encodeURIComponent(props.account)}?v=${props.avatar}`
        : undefined;
    }
    return avatarOf(props.account);
  };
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
      data-initials={props.agent ? undefined : initials(props.name || props.account || '')}
    >
      {props.agent ? <Icon name="agent" /> : null}
      <Show when={picture()}>{(address) => <img src={address()} alt="" />}</Show>
    </span>
  );
}

/** An author with their cell. The name leads to the account if they have one here. */
export function Author(props: { of: Someone }) {
  return (
    <span class="author">
      <Avatar
        account={props.of.account}
        name={props.of.name}
        agent={props.of.agent}
        avatar={props.of.avatar}
      />
      {props.of.account ? (
        <a href={`/${encodeURIComponent(props.of.account)}`}>{props.of.name}</a>
      ) : (
        <span>{props.of.name}</span>
      )}
    </span>
  );
}
