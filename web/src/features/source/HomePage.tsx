import * as repository from '#texts/repository';
import * as t from '#texts/source';
import { createMemo, lazy, Match, Show, Switch } from 'solid-js';
import { usePatience } from '../../api/patient';
import type { EmptyData, WithoutCodeData } from '../../api/shapes';
import type { HomeAnswer } from '../../api/shapes-source';
import { Answered } from '../../app/Answered';
import { Awaited } from '../../app/Awaited';
import { pointAddress, repoAddress } from '../../app/addresses';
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

const WithoutCode = lazy(() => import('./WithoutCode'));
const EmptyRepository = lazy(() => import('./EmptyRepository'));
const LatestRelease = lazy(() => import('./LatestRelease'));
const MirrorNote = lazy(() => import('./MirrorNote'));
const Topics = lazy(() => import('./Topics'));

/** The first page of a repository: what it is, and its files at the default branch. */
export default function HomePage() {
  const page = usePage<HomeAnswer | EmptyData | WithoutCodeData>();
  return (
    <Answered page={page()} waiting={<RowsShape />}>
      {(data) => (
        <Page title={`${data().repo.owner}/${data().repo.name}`} heading="hidden">
          <Switch>
            <Match when={asHome(data())}>{(home) => <Home data={home()} />}</Match>
            <Match when={data().page === 'empty'}>
              <EmptyRepository repo={data().repo} />
            </Match>
            <Match when={data().page === 'without-code'}>
              <WithoutCode repo={data().repo} />
            </Match>
          </Switch>
        </Page>
      )}
    </Answered>
  );
}

const asHome = (data: HomeAnswer | EmptyData | WithoutCodeData) =>
  data.page === 'home' ? data : undefined;

function Home(props: { data: HomeAnswer }) {
  const missing = ({ last, last_commits, commits }: HomeAnswer) =>
    !last || !last_commits || commits === null;
  const later = usePatience(() => props.data, missing);
  const commits = createMemo(() => props.data.commits);
  return (
    <>
      <About data={props.data} />
      <Show when={props.data.repo.mirror}>
        {(mirror) => <MirrorNote repo={props.data.repo} mirror={mirror()} />}
      </Show>
      <SourceTools
        repo={props.data.repo}
        point={props.data.point}
        path=""
        middle={
          <>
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
            <Show when={!props.data.repo.description}>
              <LicenceLinks
                repo={props.data.repo}
                point={props.data.point}
                licences={props.data.licences}
              />
            </Show>
          </>
        }
      >
        <Show when={props.data.repo.template}>
          <a
            class="button quiet"
            href={`${repoAddress(props.data.repo)}/generate`}
            title={t.useTemplate}
          >
            <Icon name="copy" />
            <span class="wide-words">{t.useTemplate}</span>
            <span class="sr narrow-words">{t.useTemplate}</span>
          </a>
        </Show>
        <CloneMenu repo={props.data.repo} />
      </SourceTools>
      <Show when={missing(props.data)}>
        <p class="muted small" role="status">
          <Show when={later.wrong()}>{t.missingCommits} </Show>
          <Awaited later={later}>{t.loadingCommits}</Awaited>
        </p>
      </Show>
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
        <div class="repo-description">
          <span>{props.data.repo.description}</span>
          <LicenceLinks
            repo={props.data.repo}
            point={props.data.point}
            licences={props.data.licences}
          />
        </div>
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
      <Show when={props.data.repo.topics.length > 0}>
        <Topics of={props.data.repo.topics} />
      </Show>
    </div>
  );
}
