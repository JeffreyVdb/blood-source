import { useLocation } from '@solidjs/router';
import { createEffect, createMemo, createSignal, For, Match, Show, Switch } from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/notifications';
import { ApiError, inWords } from '../../api/client';
import { useActions } from '../../app/actions';
import { Page } from '../../app/Page';
import { withQuery } from '../../app/query';
import Refused from '../../app/Refused';
import { Empty } from '../../design/Empty';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { inText, Name } from '../../design/Name';
import { Pages } from '../../design/Pages';
import { Lines } from '../../design/Shape';
import { Time } from '../../design/Time';
import { StateIcon } from '../discussion/State';
import { WritingIcon } from '../discussion/WritingIcon';
import { Pick } from '../explore/Pick';
import { createAct } from '../settings/act';
import {
  listing,
  listPath,
  load,
  mark,
  markAll,
  ON_PAGE,
  seen,
  wantedIn,
  type Notice,
  type Reason,
  type Wanted,
} from './api';
import { unread } from './unread';
import '../issues/issues.css';
import './notifications.css';

const KINDS = [
  { value: 'all', words: t.allKinds },
  { value: 'issue', words: t.issues },
  { value: 'pull', words: t.merges },
  { value: 'repository', words: t.releases },
];

const REASONS: Record<Reason, string> = {
  author: t.author,
  comment: t.comment,
  mention: t.mention,
  assign: t.assign,
  review_requested: t.reviewRequested,
  subscribed: t.subscribed,
  watching: t.watching,
};

/** `/notifications`: what changed in the conversations and repositories that somebody follows. */
export default function NotificationsPage() {
  const location = useLocation();
  const wanted = createMemo(() => wantedIn(location.search));
  const path = createMemo(() => listPath(wanted()));
  const [failed, setFailed] = createSignal<ApiError>();
  const { run, busy, error } = createAct();
  /** The list of this address. That of another one stays on the screen until this one is there. */
  const list = () => listing();
  const isHere = () => list()?.path === path();

  const show = async (path: string) => {
    try {
      await load(path);
      setFailed(undefined);
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      setFailed(error);
    }
  };
  createEffect(path, (path) => {
    setFailed(undefined);
    void show(path);
  });

  const isNarrowed = () =>
    wanted().kind !== 'all' || wanted().repo !== '' || wanted().show === 'pinned';
  const hasUnread = () => isHere() && (list()?.items.some((one) => one.unread) ?? false);
  const repositories = createMemo(() => {
    const names = (list()?.items ?? []).map(({ repository }) => repository.full_name);
    const all = new Set([...(wanted().repo ? [wanted().repo] : []), ...names]);
    return [
      { value: '', words: t.allRepositories },
      ...[...all].sort().map((name) => ({ value: name, words: name })),
    ];
  });
  /** A repository that is gone, or that somebody may no longer see. */
  const isRepositoryGone = () => failed()?.status === 404 && wanted().repo !== '';

  return (
    <Show when={failed()?.status !== 401} fallback={<Refused error={failed()!} />}>
      <Page title={t.title}>
        <p class="prose">{t.about({ link: (words) => <a href="/user/waiting">{words}</a> })}</p>
        <div class="list-tools notice-tools">
          <Shown wanted={wanted()} />
          <Pick label={t.kind} name="kind" value={wanted().kind} options={KINDS} />
          <Show when={repositories().length > 2 || wanted().repo}>
            <Pick label={t.repository} name="repo" value={wanted().repo} options={repositories()} />
          </Show>
          <Show when={hasUnread()}>
            <button
              class="button quiet notice-all"
              type="button"
              aria-busy={busy('all') ? 'true' : 'false'}
              onClick={() => void run('all', () => markAll(wanted(), list()!), t.markedAll)}
            >
              <Icon name="check" />
              {isNarrowed() ? t.markThese : t.markAll}
            </button>
          </Show>
        </div>
        <FormError text={error()} />
        <Show when={isHere() && !failed() && unread() > seen()}>
          <p>
            {t.newer({
              button: (words) => (
                <button class="as-link" type="button" onClick={() => void show(path())}>
                  {words}
                </button>
              ),
            })}
          </p>
        </Show>
        <Switch
          fallback={
            <div class="late">
              <Lines class="sheet shape-rows" count={6} />
            </div>
          }
        >
          <Match when={isRepositoryGone()}>
            <div class="sheet panel nothing-fits">
              <p>{t.repositoryGone}</p>
              <WithoutFilters />
            </div>
          </Match>
          <Match when={failed()}>
            {(error) => (
              <>
                <div
                  class={['notice', isHere() ? 'wait' : 'fail', { 'on-clot': !isHere() }]}
                  role="alert"
                >
                  <Icon name={isHere() ? 'wait' : 'issue'} />
                  <p>
                    <strong>{inWords(error())}</strong>{' '}
                    {isHere() ? <>{common.saidBefore} </> : null}
                    <button class="as-link" type="button" onClick={() => void show(path())}>
                      {common.tryAgain}
                    </button>
                  </p>
                </div>
                <Show when={isHere()}>
                  <List />
                </Show>
              </>
            )}
          </Match>
          <Match when={list() && (list()!.items.length > 0 || !isHere())}>
            <List />
            <Pages
              page={wanted().page}
              more={isHere() && list()!.total > wanted().page * ON_PAGE}
              label={t.pages}
            />
          </Match>
          <Match when={isHere()}>
            <None wanted={wanted()} isNarrowed={isNarrowed()} />
          </Match>
        </Switch>
      </Page>
    </Show>
  );
}

/** Unread and pinned ones, all, or only those that are pinned. */
function Shown(props: { wanted: Wanted }) {
  const location = useLocation();
  const one = (value: Wanted['show'], words: string) => (
    <a
      href={withQuery(location, {
        show: value === 'unread' ? undefined : value,
        page: undefined,
      })}
      aria-current={props.wanted.show === value ? 'true' : undefined}
    >
      {words}
    </a>
  );
  return (
    <nav class="segments" aria-label={t.show}>
      {one('unread', t.unreadAndPinned)}
      {one('all', t.all)}
      {one('pinned', t.pinnedOnes)}
    </nav>
  );
}

function WithoutFilters() {
  const location = useLocation();
  return (
    <a href={withQuery(location, { kind: undefined, repo: undefined, page: undefined })}>
      {t.withoutFilters}
    </a>
  );
}

/** Why the list is empty: that is good news, a choice, or a filter that lets nothing through. */
function None(props: { wanted: Wanted; isNarrowed: boolean }) {
  return (
    <Switch
      fallback={
        <Empty title={t.nothing}>
          <p class="prose">{t.nothingAbout}</p>
          <a class="button" href="/notifications?show=all">
            {t.seeAll}
          </a>
        </Empty>
      }
    >
      <Match when={props.isNarrowed || props.wanted.page > 1}>
        <div class="sheet panel nothing-fits">
          <p>{t.noneFit}</p>
          <WithoutFilters />
        </div>
      </Match>
      <Match when={props.wanted.show !== 'unread'}>
        <p class="sheet panel">{props.wanted.show === 'pinned' ? t.nonePinned : t.noneYet}</p>
      </Match>
    </Switch>
  );
}

function List() {
  let box: HTMLElement | undefined;
  const rowNow = () => document.activeElement?.closest('.notice-row');
  const step = (by: 1 | -1) => {
    const links = [...(box?.querySelectorAll<HTMLElement>('.notice-title') ?? [])];
    const at = links.findIndex((link) => link.closest('.notice-row') === rowNow());
    links[at < 0 ? 0 : at + by]?.focus();
  };
  const press = (what: string) => rowNow()?.querySelector<HTMLElement>(what)?.click();
  const group = t.thisList;
  useActions(() => [
    { words: t.next, group, keys: 'j', unlisted: true, run: () => step(1) },
    { words: t.previous, group, keys: 'k', unlisted: true, run: () => step(-1) },
    { words: t.toggleRead, group, keys: 'e', unlisted: true, run: () => press('.notice-read') },
    { words: t.togglePin, group, keys: 'p', unlisted: true, run: () => press('.notice-pin') },
  ]);
  return (
    <ul class="rows sheet entries" aria-label={t.title} ref={(element) => (box = element)}>
      <For each={listing()?.items ?? []} keyed={(one) => one.id}>
        {(one) => <Row of={one()} />}
      </For>
    </ul>
  );
}

function Row(props: { of: Notice }) {
  // Each row on its own, so that one can go on with the next while the server is at work.
  const { run, busy, error } = createAct();
  const subject = () => props.of.subject;
  const title = () => inText(subject().title);
  /** Below the host that the browser is at: the server can have another name for itself. */
  const address = () => {
    const { pathname, hash } = new URL(subject().html_url);
    return pathname + hash;
  };
  const number = () => /\/(?:issues|pulls)\/(\d+)$/.exec(address())?.[1];
  const opened = () => {
    // The page that opens says itself if something is wrong with it.
    if (props.of.unread) mark(props.of, { unread: false }).catch(() => {});
  };
  return (
    <li class={['notice-row', { unread: props.of.unread, gone: props.of.gone }]}>
      <Kind of={subject()} />
      <div class="entry">
        <p class="entry-name">
          <Show
            when={!props.of.gone}
            fallback={
              <span class="notice-title" tabindex="-1">
                <Name of={subject().title} />
              </span>
            }
          >
            <a
              class="notice-title"
              href={address()}
              onClick={opened}
              onAuxClick={(event) => event.button === 1 && opened()}
            >
              <Show when={props.of.unread}>
                <span class="sr">{t.unread} </span>
              </Show>
              <Name of={subject().title} />
            </a>
          </Show>
          <Show when={props.of.pinned && !props.of.gone}>
            <span class="label notice-pinned">
              <WritingIcon name="pin" />
              {t.pinned}
            </span>
          </Show>
        </p>
        <Show when={!props.of.gone} fallback={<p role="status">{t.gone}</p>}>
          <p class="issue-about">
            <span class="address num">
              {props.of.repository.full_name}
              <Show when={number()}>{(number) => <>#{number()}</>}</Show>
            </span>
            <span>{REASONS[props.of.reason]}</span>
            <Time at={props.of.updated_at} />
          </p>
        </Show>
        <FormError text={error()} />
      </div>
      <Show when={!props.of.gone}>
        <span class="end notice-end">
          <button
            class="icon-button notice-read"
            type="button"
            aria-busy={busy('read') ? 'true' : undefined}
            aria-label={(props.of.unread ? t.markRead : t.markUnread)({ title: title() })}
            title={(props.of.unread ? t.markRead : t.markUnread)({ title: title() })}
            onClick={() => void run('read', () => mark(props.of, { unread: !props.of.unread }))}
          >
            {props.of.unread ? <Icon name="check" /> : <WritingIcon name="unread" />}
          </button>
          <button
            class="icon-button notice-pin"
            type="button"
            aria-busy={busy('pin') ? 'true' : undefined}
            aria-label={(props.of.pinned ? t.unpin : t.pin)({ title: title() })}
            title={(props.of.pinned ? t.unpin : t.pin)({ title: title() })}
            onClick={() =>
              void run('pin', () =>
                mark(
                  props.of,
                  // What is pinned is there to come back to, so it counts as read.
                  props.of.pinned ? { pinned: false } : { pinned: true, unread: false },
                ),
              )
            }
          >
            <WritingIcon name="pin" />
          </button>
        </span>
      </Show>
    </li>
  );
}

/** What it is about and how that stands, as an icon with words for screen readers. */
function Kind(props: { of: Notice['subject'] }) {
  return (
    <Show
      when={props.of.state !== '' && props.of}
      fallback={
        <span class="notice-release" title={t.release}>
          <Icon name="tag" />
          <span class="sr">{t.release}</span>
        </span>
      }
    >
      {(of) => (
        <StateIcon
          of={{
            merge: of().type === 'Pull',
            draft: false,
            state: of().state as Exclude<Notice['subject']['state'], ''>,
          }}
        />
      )}
    </Show>
  );
}
