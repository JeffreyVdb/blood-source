import * as repository from '#texts/repository';
import * as t from '#texts/source';
import { createMemo, lazy, Match, Show, Switch } from 'solid-js';
import { usePatience } from '../../api/patient';
import type { EmptyData } from '../../api/shapes';
import type { HomeAnswer } from '../../api/shapes-source';
import { Answered } from '../../app/Answered';
import { pointAddress } from '../../app/addresses';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Icon } from '../../design/Icon';
import { RowsShape } from '../../design/Shape';
import { CloneMenu } from '../repository/CloneMenu';
import { Entries } from './Entries';
import { LicenceLinks } from './LicenceLinks';
import { Readme } from './Markdown';
import { SourceTools } from './SourceTools';
import './source.css';

const EmptyRepository = lazy(() => import('./EmptyRepository'));
const LatestRelease = lazy(() => import('./LatestRelease'));
const Topics = lazy(() => import('./Topics'));

/** The first page of a repository: what it is, and its files at the default branch. */
export default function HomePage() {
  const page = usePage<HomeAnswer | EmptyData>();
  return (
    <Answered page={page()} waiting={<RowsShape />}>
      {(data) => (
        <Page title={`${data().repo.owner}/${data().repo.name}`} heading="hidden">
          <Switch>
            <Match when={asHome(data())}>{(home) => <Home data={home()} />}</Match>
            <Match when={data().page === 'empty'}>
              <EmptyRepository repo={data().repo} />
            </Match>
          </Switch>
        </Page>
      )}
    </Answered>
  );
}

const asHome = (data: HomeAnswer | EmptyData) => (data.page === 'home' ? data : undefined);

function Home(props: { data: HomeAnswer }) {
  usePatience(
    () => props.data,
    ({ last, last_commits, commits }) => !last || !last_commits || commits === null,
  );
  const commits = createMemo(() => props.data.commits);
  return (
    <>
      <About data={props.data} />
      <SourceTools
        repo={props.data.repo}
        point={props.data.point}
        path=""
        middle={
          <a
            class="count-link"
            href={pointAddress(props.data.repo, props.data.point, '', 'commits')}
          >
            <Icon name="commit" />
            <Show when={commits() !== null} fallback={repository.commits}>
              <span>
                {t.commits({
                  count: commits() ?? 0,
                  number: (words) => <strong class="num">{words}</strong>,
                })}
              </span>
            </Show>
          </a>
        }
      >
        <CloneMenu repo={props.data.repo} />
      </SourceTools>
      <Entries tree={props.data} path="" />
      <Readme repo={props.data.repo} point={props.data.point} readme={props.data.readme} />
    </>
  );
}

function About(props: { data: HomeAnswer }) {
  const website = () => {
    const { website } = props.data.repo;
    return /^https?:\/\//i.test(website) ? website : undefined;
  };
  return (
    <div class="about">
      <Show when={props.data.repo.description}>
        <p class="prose">{props.data.repo.description}</p>
      </Show>
      <Show when={website()}>
        {(address) => (
          <a class="address" href={address()} rel="nofollow noopener noreferrer external">
            {address().replace(/^https?:\/\//i, '')}
          </a>
        )}
      </Show>
      <Show when={props.data.release}>
        {(release) => <LatestRelease repo={props.data.repo} release={release()} />}
      </Show>
      <LicenceLinks
        repo={props.data.repo}
        point={props.data.point}
        licences={props.data.licences}
      />
      <Show when={props.data.repo.topics.length > 0}>
        <Topics of={props.data.repo.topics} />
      </Show>
    </div>
  );
}
