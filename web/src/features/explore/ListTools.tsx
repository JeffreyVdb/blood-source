import { useLocation, useNavigate } from '@solidjs/router';
import { createEffect, createUniqueId, For, onCleanup } from 'solid-js';
import { useActions } from '../../app/actions';
import { withQuery } from '../../app/query';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';

/** Between two letters of somebody who types, so that not each of them is a question. */
const TYPING_MS = 90;

/**
 * Searches the list on the page as somebody types. The words are `?q=` in the address, so a
 * search can be sent to somebody, and going back leads to the page before it.
 */
export function SearchList(props: { label: string; q: string }) {
  const location = useLocation();
  const navigate = useNavigate();
  const id = createUniqueId();
  let field: HTMLInputElement | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  onCleanup(() => clearTimeout(timer));

  // The address can change without the field, as when somebody goes back.
  createEffect(
    () => props.q,
    (q) => {
      if (field && document.activeElement !== field) field.value = q;
    },
  );
  const search = () => {
    clearTimeout(timer);
    const q = field?.value.trim();
    const now = new URLSearchParams(location.search).get('q') ?? '';
    if (q === now) return;
    navigate(withQuery(location, { q, page: undefined }), { replace: true, scroll: false });
  };
  useActions(() => [
    {
      words: props.label,
      group: 'This page',
      icon: 'search',
      keys: '/',
      run: () => field?.focus(),
    },
  ]);

  return (
    <form
      class="list-search"
      role="search"
      onSubmit={(event) => {
        event.preventDefault();
        search();
      }}
    >
      <Icon name="search" />
      <label class="sr" for={id}>
        {props.label}
      </label>
      <input
        ref={(element) => (field = element)}
        class="input"
        id={id}
        type="search"
        name="q"
        defaultValue={props.q}
        placeholder={props.label}
        autocomplete="off"
        autocapitalize="none"
        autocorrect="off"
        spellcheck="false"
        onInput={() => {
          clearTimeout(timer);
          timer = setTimeout(search, TYPING_MS);
        }}
      />
    </form>
  );
}

/** One of a few ways to sort or to filter. Each is a link, so pointing at it fetches its list. */
export function Pick(props: {
  /** What is chosen: 'Sort by'. */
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
      label={`${props.label}: ${now()?.words}`}
      button={
        <>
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
  { value: 'pushed', words: 'Last push' },
  { value: 'name', words: 'Name' },
  { value: 'newest', words: 'Newest' },
];
