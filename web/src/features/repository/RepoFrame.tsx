import { useLocation, useParams, type RouteSectionProps } from '@solidjs/router';
import * as t from '#texts/repository';
import { createEffect, createMemo, createSignal, For, lazy, Loading, Show } from 'solid-js';
import { fetchPage } from '../../api/page';
import type { HomeData, OfRepo, Point, Repo } from '../../api/shapes';
import { useActions, type Action } from '../../app/actions';
import { accountAddress, pointAddress, repoAddress, repoPicture } from '../../app/addresses';
import { Extra } from '../../app/Extra';
import { RepoContext } from '../../app/repo';
import { usePage } from '../../app/use-page';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { isPhone } from '../../design/media';
import { Tabs, type Tab } from '../../design/Tabs';

const GoToFile = lazy(() => import('./GoToFile'));
const Follow = lazy(() => import('../following/Follow'));

/**
 * What all pages of a repository have around them: its name, who can see it, and the ways to its
 * parts. It stays when one goes from page to page. What it says comes with the answer of the page.
 */
export default function RepoFrame(props: RouteSectionProps) {
  const params = useParams<{ owner: string; repo: string }>();
  const location = useLocation();
  const page = usePage<(OfRepo & { point?: Point }) | HomeData>();
  const home = () => `/${encodeURIComponent(params.owner)}/${encodeURIComponent(params.repo)}`;

  // Known from another page of the repository, when this one has no answer yet, or none at all.
  const [other, setOther] = createSignal<{ home: string; repo: Repo }>();
  const repo = createMemo<Repo | undefined>((before) => {
    const now = page().data?.repo;
    if (now) return now;
    const known = before && repoAddress(before) === home() ? before : undefined;
    const from = other();
    return known ?? (from?.home === home() ? from.repo : undefined);
  });
  const point = () => page().data?.point;
  createEffect(
    () =>
      page().error?.status === 404 && !repo() && location.pathname !== home() ? home() : undefined,
    (home) => {
      if (!home) return;
      void fetchPage<OfRepo>(home).then(({ data }) => {
        if (data?.repo) setOther({ home, repo: data.repo });
      });
    },
  );

  const [finding, setFinding] = createSignal(false);
  const path = () => location.pathname;
  const tabs = createMemo<Tab[]>(() => {
    const now = repo();
    if (!now) return [];
    const at = home();
    const here = point() ?? { kind: 'branch' as const, name: now.default_branch };
    const rest = path().slice(at.length);
    const list: Tab[] = [];
    if (now.has.code) {
      list.push({
        words: t.files,
        icon: 'folder',
        to: pointAddress(now, here),
        current: /^(\/(src|blame|licence)(\/|$)|$)/.test(rest),
        keys: 'g f',
      });
    }
    if (now.has.code && !now.empty) {
      // On phones, keep the total with Commits and leave the branch row for the licence.
      const data = page().data;
      const commits =
        isPhone() && data && 'page' in data && data.page === 'home' ? data.commits : null;
      list.push(
        {
          words: t.commits,
          count: commits ?? undefined,
          icon: 'commit',
          to: pointAddress(now, here, '', 'commits'),
          current: /^\/(commits?|graph)(\/|$)/.test(rest),
          keys: 'g c',
        },
        {
          words: t.branches,
          icon: 'branch',
          to: `${at}/branches`,
          count: now.branches,
          current: /^\/(branches|compare)(\/|$)/.test(rest),
          keys: 'g b',
        },
        {
          words: t.tags,
          icon: 'tag',
          to: `${at}/tags`,
          count: now.tags,
          current: rest.startsWith('/tags'),
          keys: 'g t',
        },
      );
    }
    if (now.has.releases && (now.releases > 0 || now.may_write_releases)) {
      list.push({
        words: t.releases,
        icon: 'download',
        to: `${at}/releases`,
        count: now.releases,
        current: /^\/releases(\/|$)/.test(rest),
        keys: 'g l',
      });
    }
    if (now.has.issues) {
      list.push({
        words: t.issues,
        icon: 'issue',
        to: `${at}/issues`,
        count: now.open.issues,
        current: /^\/(issues|labels|milestones?)(\/|$)/.test(rest),
        keys: 'g i',
      });
    } else if (now.has.tracker) {
      list.push({
        words: t.issues,
        icon: 'issue',
        to: now.has.tracker,
        isOutside: true,
        current: false,
        keys: 'g i',
      });
    }
    if (now.has.merge_requests) {
      list.push({
        words: t.mergeRequests,
        icon: 'pull',
        to: `${at}/pulls`,
        count: now.open.merge_requests,
        current: /^\/pulls(\/|$)/.test(rest),
        keys: 'g m',
      });
    }
    if (now.has.board) {
      list.push({
        words: t.board,
        icon: 'board',
        to: `${at}/board`,
        current: /^\/(board|projects)(\/|$)/.test(rest),
        keys: 'g o',
      });
    }
    if (now.has.wiki) {
      const elsewhere = now.wiki_address;
      list.push({
        words: t.wiki,
        icon: 'wiki',
        to: elsewhere ?? `${at}/wiki`,
        isOutside: elsewhere !== undefined,
        current: !elsewhere && /^\/wiki(\/|$)/.test(rest),
        keys: 'g w',
      });
    }
    if (now.has.actions) {
      list.push({
        words: t.actions,
        icon: 'run',
        to: `${at}/actions`,
        current: /^\/actions(\/|$)/.test(rest),
        keys: 'g a',
      });
    }
    if (now.permission === 'admin' || now.permission === 'owner') {
      list.push({
        words: t.settings,
        icon: 'gear',
        to: `${at}/settings`,
        current: rest.startsWith('/settings'),
        keys: 'g s',
      });
    }
    if (isPhone()) {
      const first = ['folder', 'pull', 'run', 'issue'];
      const rank = (tab: Tab) => first.indexOf(tab.icon ?? '');
      return list.toSorted(
        (a, b) => (rank(a) < 0 ? first.length : rank(a)) - (rank(b) < 0 ? first.length : rank(b)),
      );
    }
    return list;
  });

  useActions(() => {
    const now = repo();
    if (!now) return [];
    const group = `${now.owner}/${now.name}`;
    const pages: Action[] = tabs().map(({ words, icon, to, keys, isOutside }) => ({
      words,
      group,
      icon,
      keys,
      ...(isOutside ? { run: () => window.location.assign(to) } : { to }),
    }));
    if (now.empty || !now.has.code) return pages;
    return [
      { words: t.goToFile, group, icon: 'file', keys: 't', run: () => setFinding(true) },
      ...pages,
    ];
  });

  return (
    <RepoContext value={{ repo, point, findFile: () => setFinding(true) }}>
      <Show when={repo()}>
        {(repo) => (
          <div class="repo-head">
            <Name repo={repo()} atHome={path() === home() || path() === home() + '/'} />
            <RepoTabs label={`${repo().owner}/${repo().name}`} tabs={tabs()} />
          </div>
        )}
      </Show>
      {props.children}
      <Loading fallback={null}>
        <Show when={finding() && repo()}>
          {(repo) => <GoToFile repo={repo()} point={point()} onClose={() => setFinding(false)} />}
        </Show>
      </Loading>
    </RepoContext>
  );
}

/** When the tabs scroll, keep a second way to reach even the last one. */
function RepoTabs(props: { label: string; tabs: Tab[] }) {
  const [overflow, setOverflow] = createSignal(false);
  return (
    <div class="repo-tabs">
      <Tabs label={props.label} tabs={props.tabs} onOverflow={setOverflow} />
      <Show when={overflow()}>
        <Menu
          class="bar-link"
          button={
            <>
              {t.moreTabs}
              <Icon name="down" />
            </>
          }
          label={t.allTabs}
          title={t.allTabs}
          align="end"
        >
          <For each={props.tabs}>
            {(tab) => (
              <a
                href={tab.to}
                aria-current={tab.current ? 'page' : undefined}
                rel={tab.isOutside ? 'nofollow noopener noreferrer external' : undefined}
              >
                <Icon name={tab.current ? 'check' : (tab.icon ?? 'arrow')} />
                {tab.words}
              </a>
            )}
          </For>
        </Menu>
      </Show>
    </div>
  );
}

/** Its picture, or the sign of a repository. The label beside the name says that it is private. */
function RepoPicture(props: { repo: Repo }) {
  return (
    <Show
      when={repoPicture(props.repo)}
      fallback={props.repo.private ? <Icon name="lock" /> : !isPhone() && <Icon name="repo" />}
    >
      {(address) => <img class="repo-picture" src={address()} alt="" width="28" height="28" />}
    </Show>
  );
}

function Name(props: { repo: Repo; atHome: boolean }) {
  return (
    <div class="repo-name">
      <RepoPicture repo={props.repo} />
      <p>
        <a href={accountAddress(props.repo.owner)}>{props.repo.owner}</a>
        <span class="repo-slash"> / </span>
        <a class="repo-own" href={repoAddress(props.repo)}>
          {props.repo.name}
        </a>
      </p>
      <Show when={props.repo.private}>
        <span class="label">{t.isPrivate}</span>
      </Show>
      <Show when={props.repo.template}>
        <span class="label">{t.template}</span>
      </Show>
      <Show when={props.repo.mirror}>
        <span class="label">{t.mirror}</span>
      </Show>
      <Show when={props.repo.archived}>
        <span class="label">{t.archived}</span>
      </Show>
      {/* Its place is kept, and on a phone it is only on the first page. */}
      <div class={['follow', { 'wide-only': !props.atHome }]}>
        <Extra>
          <Follow repo={props.repo} />
        </Extra>
      </div>
    </div>
  );
}
