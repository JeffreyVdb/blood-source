import { lazy, Loading, Match, Show, Switch } from 'solid-js';
import type { FrontData, StartData } from '../../api/shapes-people';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { counted } from '../../app/query';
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
    <Answered page={page()} waiting={<RowsShape title="Your repositories" />}>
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
    <Page title="Your repositories">
      <Show when={props.data.server?.ready === false}>
        <div class="notice wait" role="status">
          <Icon name="wait" />
          <p>
            <strong>The server is not ready.</strong> It is running, but something it needs is
            missing. Its log says what: on standard error, or with <code>journalctl</code> under
            systemd.
          </p>
        </div>
      </Show>
      <div class="beside">
        <section class="stack" aria-label="Your repositories">
          <Show when={!hasNone()}>
            <div class="list-tools">
              <SearchList label="Find one of your repositories" q={props.data.q} />
              <a class="button" href="/repo/create">
                <Icon name="plus" />
                <span>
                  New<span class="wide-words"> repository</span>
                </span>
              </a>
            </div>
          </Show>
          <Listed
            list={list()}
            narrowed={props.data.q !== ''}
            thing="repository of yours"
            q={props.data.q}
            none={
              <Empty title="No repositories yet">
                <p>
                  Yours will be here, with those of your organisations and those that others share
                  with you.
                </p>
                <a class="button" href="/repo/create">
                  New repository
                </a>
              </Empty>
            }
          >
            <RepositoryRows items={list().items} />
            <p class="list-count muted num">
              {counted(list().total, 'repository', 'repositories')}, last push first.{' '}
              <a href="/explore/repos">Explore all on this server</a>
            </p>
          </Listed>
        </section>
        <Aside data={props.data} />
      </div>
    </Page>
  );
}
