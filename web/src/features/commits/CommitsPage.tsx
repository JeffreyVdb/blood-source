import { useLocation } from '@solidjs/router';
import * as common from '#texts/common';
import * as t from '#texts/commits';
import { createEffect, createMemo, For, onSettled, Show } from 'solid-js';
import { forget, pageAddress } from '../../api/page';
import { usePatience, type Later } from '../../api/patient';
import type { CommitsData } from '../../api/shapes-history';
import { pointAddress, pointName, repoAddress } from '../../app/addresses';
import { useActions } from '../../app/actions';
import { Answered } from '../../app/Answered';
import { Awaited } from '../../app/Awaited';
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
    <Answered page={page()} waiting={<RowsShape title={t.title} />}>
      {(data) => <Commits data={data()} />}
    </Answered>
  );
}

function Commits(props: { data: CommitsData }) {
  const list = createMemo(() => loadedFor(props.data));
  const title = () => {
    const { point, path } = props.data;
    if (path) return t.titleOfPath({ path });
    return point ? t.titleAt({ point: pointName(point) }) : t.titleOfAll;
  };
  const later = usePatience(
    () => props.data,
    ({ complete, path, graph }) => !complete || (!path && !graph),
  );
  const all = () => `${repoAddress(props.data.repo)}/graph`;
  useActions(() => [
    {
      words: t.showAll,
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
          words={t.allBranches}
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
                {props.data.kind === 'dir' ? t.openDirectory : t.openFile}
              </a>
            )}
          </Show>
          <Show when={!props.data.path && props.data.point && props.data.repo.branches > 1}>
            <a class="button quiet" href={all()}>
              <Icon name="branch" />
              {t.allBranches}
            </a>
          </Show>
        </div>
      </div>
      <Show when={props.data.path && !props.data.kind}>
        <p class="muted">{t.gone}</p>
      </Show>
      <Show when={props.data.path} fallback={<CommitList repo={props.data.repo} list={list()} />}>
        <Days data={props.data} list={list()} />
      </Show>
      <More list={list()} lacks={!props.data.complete} later={later} />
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
function More(props: { list: Loaded; lacks: boolean; later: Later }) {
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
        <p role="status">{t.changed}</p>
        <button
          class="button quiet"
          type="button"
          onClick={() => forget(pageAddress(location.pathname))}
        >
          {t.showNew}
        </button>
      </Show>
      <Show when={state() === 'wrong'}>
        <p role="alert">{props.list.wrong()}</p>
        <button class="button quiet" type="button" onClick={load}>
          {common.tryAgain}
        </button>
      </Show>
      <Show when={state() === 'more'}>
        <button
          class="button quiet"
          type="button"
          aria-busy={props.list.busy() ? 'true' : 'false'}
          onClick={load}
        >
          {t.more}
        </button>
      </Show>
      <Show when={state() === 'end' && props.lacks}>
        <p class="muted small" role="status">
          <Awaited later={props.later}>{t.finding}</Awaited>
        </p>
      </Show>
      <Show
        when={state() === 'end' && !props.lacks && (props.list.cut() || props.list.count() > 20)}
      >
        <p class="muted small">
          {props.list.cut() ? t.noTime : t.end({ count: props.list.count() })}
        </p>
      </Show>
    </div>
  );
}
