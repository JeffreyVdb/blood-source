import { lazy, Loading, Match, Show, Switch } from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/start';
import type { FrontData, StartData } from '../../api/shapes-people';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Empty } from '../../design/Empty';
import { Icon } from '../../design/Icon';
import { RowsShape } from '../../design/Shape';
import { SearchList } from '../explore/ListTools';
import { Listed, RepositoryRows } from '../explore/Repositories';
import { Aside } from './Aside';
import './start.css';

/** Strangers have a page of their own, whose code nobody else needs. */
const Front = lazy(() => import('./Front'));

/** `/`: what somebody works on, or for a stranger what this server is. */
export default function StartPage() {
  const page = usePage<StartData | FrontData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.title} />}>
      {(data) => (
        <Switch>
          <Match when={asStart(data())}>{(start) => <Start data={start()} />}</Match>
          <Match when={asFront(data())}>
            {(front) => (
              <Loading fallback={null}>
                <Front data={front()} />
              </Loading>
            )}
          </Match>
        </Switch>
      )}
    </Answered>
  );
}

const asStart = (data: StartData | FrontData) => (data.page === 'start' ? data : undefined);
const asFront = (data: StartData | FrontData) => (data.page === 'front' ? data : undefined);

function Start(props: { data: StartData }) {
  const list = () => props.data.repositories;
  const hasNone = () => list().total === 0 && !props.data.q;
  return (
    <Page title={t.title}>
      <Show when={props.data.server?.ready === false}>
        <div class="notice wait" role="status">
          <Icon name="wait" />
          <p>
            {t.notReady({
              strong: (words) => <strong>{words}</strong>,
              log: (words) => <code>{words}</code>,
            })}
          </p>
        </div>
      </Show>
      <div class="beside">
        <section class="stack" aria-label={t.title}>
          <Show when={!hasNone()}>
            <div class="list-tools">
              <SearchList label={t.find} q={props.data.q} />
              <a class="button" href="/repo/create">
                <Icon name="plus" />
                <span>
                  <span class="narrow-words">{t.newShort}</span>
                  <span class="wide-words">{common.newRepository}</span>
                </span>
              </a>
            </div>
          </Show>
          <Listed
            list={list()}
            narrowed={props.data.q !== ''}
            q={props.data.q}
            noSuch={t.noSuch}
            noneFits={t.noneFits}
            none={
              <Empty title={t.none}>
                <p>{t.noneHint}</p>
                <a class="button" href="/repo/create">
                  {common.newRepository}
                </a>
              </Empty>
            }
          >
            <RepositoryRows items={list().items} />
            <p class="list-count muted num">
              {t.count({ count: list().total })} <a href="/explore/repos">{t.exploreAll}</a>
            </p>
          </Listed>
        </section>
        <Aside data={props.data} />
      </div>
    </Page>
  );
}
