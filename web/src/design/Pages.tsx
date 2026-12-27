import * as t from '#texts/list';
import { useLocation } from '@solidjs/router';
import { Show } from 'solid-js';

/**
 * Links to the pages before and after. The number is `?page=` in the address, counted from 1. A second
 * list on the same page has another `name` for it, and an `anchor` where it begins.
 */
export function Pages(props: {
  page: number;
  more: boolean;
  label?: string;
  name?: string;
  anchor?: string;
}) {
  const location = useLocation();
  const to = (page: number) => {
    const query = new URLSearchParams(location.search);
    const name = props.name ?? 'page';
    if (page > 1) query.set(name, String(page));
    else query.delete(name);
    const text = query.toString();
    const anchor = props.anchor ? `#${props.anchor}` : '';
    return location.pathname + (text && `?${text}`) + anchor;
  };
  return (
    <Show when={props.more || props.page > 1}>
      <nav class="pages" aria-label={props.label ?? t.pages}>
        <Show when={props.page > 1}>
          <a class="button quiet" rel="prev" href={to(props.page - 1)}>
            {t.previous}
          </a>
        </Show>
        <span class="num muted">{t.page({ page: props.page })}</span>
        <Show when={props.more}>
          <a class="button quiet" rel="next" href={to(props.page + 1)}>
            {t.next}
          </a>
        </Show>
      </nav>
    </Show>
  );
}
