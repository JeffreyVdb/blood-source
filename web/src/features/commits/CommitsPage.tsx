import { useLocation } from '@solidjs/router';
import { number } from '../../app/language';
import { createEffect, createMemo, For, onSettled, Show } from 'solid-js';
import { forget, pageAddress } from '../../api/page';
import { usePatience } from '../../api/patient';
import type { CommitsData } from '../../api/shapes-history';
import { pointAddress, pointName, repoAddress } from '../../app/addresses';
import { useActions } from '../../app/actions';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Icon } from '../../design/Icon';
import { watchNear } from '../../design/near';
import { RowsShape } from '../../design/Shape';
import { Crumbs } from '../repository/Crumbs';
import { RefSwitcher } from '../repository/RefSwitcher';
import { CommitList } from './CommitList';
import { CommitRows } from './CommitRows';
import { byDay } from './days';
import { loadedFor, type Loaded } from './loaded';
import './history.css';

/** `/{owner}/{repo}/commits/{branch,tag,commit}/... and /graph` */
export default function CommitsPage() {
  const page = usePage<CommitsData>();
  return (
    <Answered page={page()} waiting={<RowsShape title="Commits" />}>
      {(data) => <Commits data={data()} />}
    </Answered>
  );
}

function Commits(props: { data: CommitsData }) {
  const list = createMemo(() => loadedFor(props.data));
  const title = () => {
    const { point, path } = props.data;
    if (path) return `History of ${path}`;
    return point ? `Commits at ${pointName(point)}` : 'Commits of all branches';
  };
  usePatience(() => !props.data.complete || (!props.data.path && !props.data.graph));
  const all = () => `${repoAddress(props.data.repo)}/graph`;
  useActions(() => [
    {
      words: 'Show the commits of all branches',
      group: `${props.data.repo.owner}/${props.data.repo.name}`,
      icon: 'branch',
      to: all(),
    },
  ]);

  return (
    <Page title={title()} heading={props.data.path ? 'own' : 'hidden'}>
      <div class="source-tools">
        <RefSwitcher
          repo={props.data.repo}
          point={props.data.point ?? undefined}
          words="All branches"
          to={(point) => pointAddress(props.data.repo, point, props.data.path, 'commits')}
        />
        <Show when={props.data.path ? props.data.point : null}>
          {(point) => (
            <Crumbs repo={props.data.repo} point={point()} path={props.data.path} view="commits" />
          )}
        </Show>
        <div class="source-tools-end">
          <Show when={props.data.path && props.data.kind ? props.data.point : null}>
            {(point) => (
              <a
                class="button quiet"
                href={pointAddress(props.data.repo, point(), props.data.path)}
              >
                <Icon name={props.data.kind === 'dir' ? 'folder' : 'file'} />
                {props.data.kind === 'dir' ? 'Open the directory' : 'Open the file'}
              </a>
            )}
          </Show>
          <Show when={!props.data.path && props.data.point && props.data.repo.branches > 1}>
            <a class="button quiet" href={all()}>
              <Icon name="branch" />
              All branches
            </a>
          </Show>
        </div>
      </div>
      <Show when={props.data.path && !props.data.kind}>
        <p class="muted">It is no longer there. This is its history until it was deleted.</p>
      </Show>
      <Show when={props.data.path} fallback={<CommitList repo={props.data.repo} list={list()} />}>
        <Days data={props.data} list={list()} />
      </Show>
      <More list={list()} isWhole={props.data.complete} />
    </Page>
  );
}

/** The history of a path has no graph. It is grouped by the days on which something changed. */
function Days(props: { data: CommitsData; list: Loaded }) {
  const days = createMemo(() => byDay(props.list.rows.slice(0, props.list.count())));
  return (
    <div class="days">
      <For each={days()} keyed={(day) => day.id}>
        {(day) => (
          <section aria-label={day().words}>
            <h2 class="day">{day().words}</h2>
            <CommitRows repo={props.data.repo} rows={day().rows} path={props.data.path} />
          </section>
        )}
      </For>
    </div>
  );
}

/** Adds commits before somebody gets to the end, and says when there is no more or it failed. */
function More(props: { list: Loaded; isWhole: boolean }) {
  const location = useLocation();
  let end: HTMLElement | undefined;
  let isNear = false;
  const load = () => props.list.load(pageAddress(location.pathname));
  onSettled(() =>
    end
      ? watchNear(end, (near) => {
          isNear = near;
          if (near && !props.list.wrong()) void load();
        })
      : undefined,
  );
  // The end can still be near when a page was added. The observer says only what changes.
  createEffect(
    () => props.list.count(),
    () => {
      const frame = requestAnimationFrame(() => isNear && void load());
      return () => cancelAnimationFrame(frame);
    },
  );
  const state = () => {
    const { list } = props;
    list.count();
    return list.changed() ? 'changed' : list.wrong() ? 'wrong' : list.more ? 'more' : 'end';
  };
  return (
    <div class="list-end" ref={(element) => (end = element)}>
      <Show when={state() === 'changed'}>
        <p role="status">The history has changed in the meantime.</p>
        <button
          class="button quiet"
          type="button"
          onClick={() => forget(pageAddress(location.pathname))}
        >
          Show it as it is now
        </button>
      </Show>
      <Show when={state() === 'wrong'}>
        <p role="alert">{props.list.wrong()}</p>
        <button class="button quiet" type="button" onClick={load}>
          Try again
        </button>
      </Show>
      <Show when={state() === 'more'}>
        <button
          class="button quiet"
          type="button"
          aria-busy={props.list.busy() ? 'true' : 'false'}
          onClick={load}
        >
          Show more commits
        </button>
      </Show>
      <Show when={state() === 'end' && props.list.count() > 20}>
        <p class="muted small">
          {props.isWhole
            ? `These are all ${number(props.list.count())} commits.`
            : 'There was no time to look further back.'}
        </p>
      </Show>
    </div>
  );
}
