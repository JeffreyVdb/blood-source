import { createEffect, For, Show } from 'solid-js';
import { number } from '../app/language';
import { Icon, type IconName } from './Icon';

export interface Tab {
  words: string;
  to: string;
  icon?: IconName;
  count?: number;
  current: boolean;
  /** It leads to another site. */
  isOutside?: boolean;
  /** For the keyboard: whoever makes the tabs also makes actions of them. */
  keys?: string;
}

/** Links to the parts of something. On a phone they go off the edge, with the current one in view. */
export function Tabs(props: { label: string; tabs: Tab[] }) {
  let nav: HTMLElement | undefined;
  createEffect(
    () => props.tabs.find((tab) => tab.current)?.words,
    () => {
      const current = nav?.querySelector<HTMLElement>('[aria-current]');
      if (!nav || !current) return;
      const tab = current.getBoundingClientRect();
      const bounds = nav.getBoundingClientRect();
      if (tab.left < bounds.left || tab.right > bounds.right)
        nav.scrollLeft += (tab.left + tab.right - bounds.left - bounds.right) / 2;
    },
  );
  return (
    <nav class="tabs" aria-label={props.label} ref={(element) => (nav = element)}>
      <For each={props.tabs} keyed={(tab) => tab.words}>
        {(tab) => (
          <a
            href={tab().to}
            aria-current={tab().current ? 'page' : undefined}
            rel={tab().isOutside ? 'nofollow noopener noreferrer external' : undefined}
          >
            <Show when={tab().icon}>{(icon) => <Icon name={icon()} />}</Show>
            {tab().words}
            <Show when={tab().count !== undefined}>
              <span class="count num">{number(tab().count ?? 0)}</span>
            </Show>
          </a>
        )}
      </For>
    </nav>
  );
}
