import { createMemo, Match, Show, Switch } from 'solid-js';
import type { EmptyData, HomeData } from '../../api/shapes';
import { Answered } from '../../app/Answered';
import { pointAddress } from '../../app/addresses';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Icon } from '../../design/Icon';
import { RowsShape } from '../../design/Shape';
import { CloneMenu } from '../repository/CloneMenu';
import { EmptyRepository } from './EmptyRepository';
import { Entries } from './Entries';
import { useLater } from './later';
import { SourceTools } from './SourceTools';
import './source.css';

/** The first page of a repository: what it is, and its files at the default branch. */
export default function HomePage() {
  const page = usePage<HomeData | EmptyData>();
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

const asHome = (data: HomeData | EmptyData) => (data.page === 'home' ? data : undefined);

function Home(props: { data: HomeData }) {
  useLater(() => props.data);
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
            <Show when={commits() !== null} fallback="Commits">
              <span>
                <strong class="num">{commits()?.toLocaleString('en-GB')}</strong>{' '}
                {commits() === 1 ? 'commit' : 'commits'}
              </span>
            </Show>
          </a>
        }
      >
        <CloneMenu repo={props.data.repo} />
      </SourceTools>
      <Entries tree={props.data} path="" />
      {/* The README belongs here: `<Rendered>` with `readme` of docs/WEB.md. */}
    </>
  );
}

function About(props: { data: HomeData }) {
  const website = () => {
    const { website } = props.data.repo;
    return /^https?:\/\//i.test(website) ? website : undefined;
  };
  return (
    <Show when={props.data.repo.description || website()}>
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
        {/* The licence belongs here, beside the website. */}
      </div>
    </Show>
  );
}
