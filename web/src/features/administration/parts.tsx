import { useLocation, useNavigate } from '@solidjs/router';
import { onCleanup, untrack } from 'solid-js';
import { Icon } from '../../design/Icon';
import { Tabs } from '../../design/Tabs';
import { Pages } from '../../design/Pages';

export const ADMIN = '/admin';

/** The address of a person in the administration. */
export const personAddress = (name: string) => `${ADMIN}/people/${encodeURIComponent(name)}`;

/** How long nobody types before the server is asked. */
const REST_MS = 200;

/** A field that looks for something while one types. The words are `?q=` in the address. */
export function Search(props: { label: string; text: string }) {
  const location = useLocation();
  const navigate = useNavigate();
  let timer: ReturnType<typeof setTimeout> | undefined;
  onCleanup(() => clearTimeout(timer));

  const go = (text: string) => {
    clearTimeout(timer);
    const query = new URLSearchParams(location.search);
    query.delete('page');
    if (text.trim()) query.set('q', text.trim());
    else query.delete('q');
    const words = query.toString();
    navigate(location.pathname + (words && `?${words}`), { replace: true, scroll: false });
  };
  return (
    <search class="search">
      <Icon name="search" />
      <input
        class="input"
        type="search"
        aria-label={props.label}
        placeholder={props.label}
        // What somebody types is ahead of the answer, so the field is only filled once.
        defaultValue={untrack(() => props.text)}
        autocomplete="off"
        autocapitalize="none"
        spellcheck="false"
        onInput={(event) => {
          const text = event.currentTarget.value;
          clearTimeout(timer);
          timer = setTimeout(() => go(text), REST_MS);
        }}
        onKeyDown={(event) => event.key === 'Enter' && go(event.currentTarget.value)}
      />
    </search>
  );
}

/** What to see of a list: `?state=` in the address. The words that somebody looks for stay. */
export function States(props: {
  label: string;
  current: string;
  states: { state: string; words: string; count?: number }[];
}) {
  const location = useLocation();
  const to = (state: string) => {
    const query = new URLSearchParams(location.search);
    query.delete('page');
    if (state) query.set('state', state);
    else query.delete('state');
    const words = query.toString();
    return location.pathname + (words && `?${words}`);
  };
  return (
    <Tabs
      label={props.label}
      tabs={props.states.map(({ state, words, count }) => ({
        words,
        count,
        to: to(state),
        current: state === props.current,
      }))}
    />
  );
}

/** The way to the rest of a long list. */
export const More = (props: { data: { total: number; at: number; size: number } }) => (
  <Pages page={props.data.at} more={props.data.at * props.data.size < props.data.total} />
);
