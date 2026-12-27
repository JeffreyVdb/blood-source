import { useLocation } from '@solidjs/router';
import type { JSX } from '@solidjs/web';
import { For, Show } from 'solid-js';
import * as t from '#texts/list';
import type { ListOf, RepoLine } from '../../api/shapes-people';
import { repoAddress } from '../../app/addresses';
import { withQuery } from '../../app/query';
import { Icon } from '../../design/Icon';
import { Pages } from '../../design/Pages';
import { Time } from '../../design/Time';

/** Repositories below each other: what each is, who sees it, and when something was pushed last. */
export function RepositoryRows(props: {
  items: RepoLine[];
  /** On the page of their owner, whose name would only be said again. */
  without?: 'owner';
}) {
  return (
    <ul class="rows sheet entries">
      <For each={props.items} keyed={(repo) => `${repo.owner}/${repo.name}`}>
        {(repo) => (
          <li>
            <Icon name={repo().private ? 'lock' : 'repo'} />
            <div class="entry">
              <p class="entry-name">
                <a href={repoAddress(repo())}>
                  <Show when={!props.without}>
                    <span class="entry-owner">{repo().owner}/</span>
                  </Show>
                  {repo().name}
                </a>
                <Show when={repo().private}>
                  <span class="label">{t.isPrivate}</span>
                </Show>
                <Show when={repo().archived}>
                  <span class="label">{t.archived}</span>
                </Show>
              </p>
              <Show when={repo().description}>
                <p class="entry-about" dir="auto">
                  {repo().description}
                </p>
              </Show>
            </div>
            <span class="end small">
              <Show when={repo().pushed_at} fallback={t.noCommits}>
                {(at) => <Time at={at()} />}
              </Show>
            </span>
          </li>
        )}
      </For>
    </ul>
  );
}

/** A page of a list, or that nothing fits. `none` stands there when there is nothing at all. */
export function Listed<T>(props: {
  list: ListOf<T>;
  /** Whether a search or a filter left things out. */
  narrowed: boolean;
  q: string;
  /** Why the list is empty: a filter left nothing, or nothing fits `q`. */
  noSuch: string;
  noneFits: (v: { words: () => JSX.Element }) => JSX.Element;
  none: JSX.Element;
  children: JSX.Element;
}) {
  const location = useLocation();
  const all = () => withQuery(location, { q: undefined, show: undefined, page: undefined });
  return (
    <Show
      when={props.list.items.length > 0}
      fallback={
        <Show when={props.narrowed || props.list.page > 1} fallback={props.none}>
          <div class="sheet panel nothing-fits">
            <p>
              <Show when={props.q} fallback={props.noSuch}>
                {props.noneFits({ words: () => <strong class="address">{props.q}</strong> })}
              </Show>
            </p>
            <a href={all()}>{t.showAll}</a>
          </div>
        </Show>
      }
    >
      {props.children}
      <Pages page={props.list.page} more={props.list.more} />
    </Show>
  );
}
