import { useLocation, useNavigate } from '@solidjs/router';
import { createEffect, createUniqueId, onCleanup } from 'solid-js';
import * as t from '#texts/list';
import { useActions } from '../../app/actions';
import { withQuery } from '../../app/query';
import { Icon } from '../../design/Icon';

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
      group: t.thisPage,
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
