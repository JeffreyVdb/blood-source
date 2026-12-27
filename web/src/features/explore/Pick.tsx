import { useLocation } from '@solidjs/router';
import * as t from '#texts/browse';
import { For } from 'solid-js';
import { withQuery } from '../../app/query';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';

/** One of a few ways to sort or to filter. Each is a link, so pointing at it fetches its list. */
export function Pick(props: {
  /** What is chosen: 'Sort by'. It has no colon. */
  label: string;
  /** Its name in the address. */
  name: string;
  value: string;
  /** The first one is what holds when the address says nothing. */
  options: { value: string; words: string }[];
}) {
  const location = useLocation();
  const now = () =>
    props.options.find((option) => option.value === props.value) ?? props.options[0];
  return (
    <Menu
      align="end"
      button={
        <>
          {/* A label and its value, as at a field. The menu shows the label too. */}
          <span class="sr">{props.label}: </span>
          {now()?.words}
          <Icon name="down" />
        </>
      }
    >
      <p class="menu-note">{props.label}</p>
      <For each={props.options} keyed={(option) => option.value}>
        {(option) => (
          <a
            class="pick"
            href={withQuery(location, {
              [props.name]: option() === props.options[0] ? undefined : option().value,
              page: undefined,
            })}
            aria-current={option().value === props.value ? 'true' : undefined}
          >
            {option().words}
            {option().value === props.value ? <Icon name="check" /> : null}
          </a>
        )}
      </For>
    </Menu>
  );
}

export const REPOSITORY_SORTS = [
  { value: 'pushed', words: t.lastPush },
  { value: 'name', words: t.byName },
  { value: 'newest', words: t.newest },
];
