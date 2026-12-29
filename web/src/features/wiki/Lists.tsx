import { useLocation } from '@solidjs/router';
import { For, Show } from 'solid-js';
import * as t from '#texts/wiki';
import type { WikiData } from '../../api/shapes-wiki';
import { shortId } from '../../app/addresses';
import { Heading, Page } from '../../app/Page';
import { Author } from '../../design/Avatar';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { named } from '../commits/CommitRow';
import { wikiAddress } from './api';

/** All pages by name, with who changed each last. */
export function List(props: { data: WikiData }) {
  return (
    <Page title={t.pages} heading="own">
      <div class="wiki-head">
        <Heading class="page-title">{t.pages}</Heading>
        <Show when={props.data.may_write}>
          <div class="wiki-tools">
            <a class="button" href={wikiAddress(props.data.repo, '_new')}>
              <Icon name="plus" />
              {t.newPage}
            </a>
          </div>
        </Show>
      </div>
      <ul class="sheet wiki-rows">
        <For each={props.data.list ?? []} keyed={(one) => one.link}>
          {(one) => (
            <li>
              <a class="wiki-name" href={wikiAddress(props.data.repo, one().link)}>
                <bdi>{one().title}</bdi>
              </a>
              <Show when={one().last}>
                {(last) => (
                  <span class="wiki-who muted">
                    <Author of={named(last().author)} />
                    <Time at={last().committed_at} />
                  </span>
                )}
              </Show>
            </li>
          )}
        </For>
      </ul>
    </Page>
  );
}

/** Who changed a page and when, also one that is gone. Each version can be read. */
export function History(props: { data: WikiData }) {
  const location = useLocation();
  const skipped = () => Number(new URLSearchParams(location.search).get('skip')) || 0;
  const here = (skip?: number) =>
    `${location.pathname}?action=_revision${skip ? `&skip=${skip}` : ''}`;
  const past = () => props.data.history;
  return (
    <Page title={t.historyOf({ title: props.data.name })} heading="own">
      <div class="wiki-head">
        <Heading class="page-title">
          <bdi>{t.historyOf({ title: props.data.name })}</bdi>
        </Heading>
        <Show when={props.data.shown}>
          {(shown) => (
            <div class="wiki-tools">
              <a class="button quiet" href={wikiAddress(props.data.repo, shown().link)}>
                {t.toPage}
              </a>
            </div>
          )}
        </Show>
      </div>
      <Show when={!props.data.shown}>
        <p class="muted">{t.gone}</p>
      </Show>
      <ul class="sheet wiki-rows">
        <For each={past()?.commits ?? []} keyed={(one) => one.id}>
          {(one) => (
            <li>
              <a
                class="wiki-name"
                href={wikiAddress(props.data.repo, one().link, { rev: one().id })}
              >
                <bdi>{one().subject || t.noMessage}</bdi>
              </a>
              <span class="wiki-who muted">
                <Author of={named(one().author)} />
                <Time at={one().committed_at} />
                <code>{shortId(one().id)}</code>
              </span>
            </li>
          )}
        </For>
      </ul>
      <Show when={past()?.complete === false}>
        <p class="muted small">{t.notAll}</p>
      </Show>
      <Show when={skipped() > 0 || past()?.next}>
        <nav class="pages" aria-label={t.pagesOfHistory}>
          <Show when={skipped() > 0}>
            <a class="button quiet" href={here()}>
              {t.newest}
            </a>
          </Show>
          <Show when={past()?.next}>
            {(next) => (
              <a class="button quiet" rel="next" href={here(next())}>
                {t.older}
              </a>
            )}
          </Show>
        </nav>
      </Show>
    </Page>
  );
}
