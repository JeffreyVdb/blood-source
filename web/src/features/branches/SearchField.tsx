import { useLocation, useNavigate } from '@solidjs/router';
import { onCleanup } from 'solid-js';
import { Icon } from '../../design/Icon';

const TYPING_MS = 120;

/** Looks for names in a list. What is looked for is `?q=` in the address, so a link keeps it. */
export function SearchField(props: { label: string; q: string }) {
  const location = useLocation();
  const navigate = useNavigate();
  let timer: ReturnType<typeof setTimeout> | undefined;
  onCleanup(() => clearTimeout(timer));
  const look = (text: string) => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      const q = text.trim();
      navigate(location.pathname + (q && `?q=${encodeURIComponent(q)}`), {
        replace: true,
        scroll: false,
      });
    }, TYPING_MS);
  };
  return (
    <div class="search-field">
      <Icon name="search" />
      <input
        class="input"
        type="search"
        aria-label={props.label}
        placeholder={props.label}
        defaultValue={props.q}
        autocomplete="off"
        autocapitalize="none"
        spellcheck="false"
        onInput={(event) => look(event.currentTarget.value)}
      />
    </div>
  );
}
