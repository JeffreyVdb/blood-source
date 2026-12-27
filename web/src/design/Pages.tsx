import { useLocation } from '@solidjs/router';
import { Show } from 'solid-js';

/** Links to the pages before and after. The number is `?page=` in the address, counted from 1. */
export function Pages(props: { page: number; more: boolean; label?: string }) {
  const location = useLocation();
  const to = (page: number) => {
    const query = new URLSearchParams(location.search);
    if (page > 1) query.set('page', String(page));
    else query.delete('page');
    const text = query.toString();
    return location.pathname + (text && `?${text}`);
  };
  return (
    <Show when={props.more || props.page > 1}>
      <nav class="pages" aria-label={props.label ?? 'Pages'}>
        <Show when={props.page > 1}>
          <a class="button quiet" rel="prev" href={to(props.page - 1)}>
            Previous
          </a>
        </Show>
        <span class="num muted">Page {props.page}</span>
        <Show when={props.more}>
          <a class="button quiet" rel="next" href={to(props.page + 1)}>
            Next
          </a>
        </Show>
      </nav>
    </Show>
  );
}
