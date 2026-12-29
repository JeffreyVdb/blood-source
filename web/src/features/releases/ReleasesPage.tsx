import { For, Show } from 'solid-js';
import * as t from '#texts/releases';
import type { ReleasesData } from '../../api/shapes-releases';
import { useActions } from '../../app/actions';
import { repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Icon } from '../../design/Icon';
import { Pages } from '../../design/Pages';
import { RowsShape } from '../../design/Shape';
import { releaseAddress, releasesAddress } from './addresses';
import { ReleaseCard } from './ReleaseCard';

/** `/{owner}/{repo}/releases`: the newest first, each with its notes and files. */
export default function ReleasesPage() {
  const page = usePage<ReleasesData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.title} />}>
      {(data) => <Releases data={data()} />}
    </Answered>
  );
}

function Releases(props: { data: ReleasesData }) {
  const repo = () => props.data.repo;
  const mayWrite = () => props.data.may_write && !repo().archived && !repo().empty;
  const write = () => `${releasesAddress(repo())}/new`;
  useActions(() =>
    mayWrite()
      ? [
          {
            words: t.create,
            group: `${repo().owner}/${repo().name}`,
            icon: 'plus',
            keys: 'n',
            to: write(),
          },
        ]
      : [],
  );
  return (
    <Page title={t.title} heading="hidden">
      <Show when={props.data.items.length > 0} fallback={<None data={props.data} to={write()} />}>
        <Show when={props.data.may_write}>
          <div class="release-tools">
            <a href={`${releasesAddress(repo())}/deleted`}>{t.toDeleted}</a>
            <Show when={mayWrite()}>
              <a class="button" href={write()}>
                <Icon name="plus" />
                {t.create}
              </a>
            </Show>
          </div>
        </Show>
        <div class="releases">
          <For each={props.data.items} keyed={(release) => release.id}>
            {(release) => (
              <article class="sheet release">
                <ReleaseCard
                  repo={repo()}
                  release={release()}
                  latest={release().id === props.data.latest}
                  mayWrite={props.data.may_write}
                >
                  <h2 class="release-name">
                    <a href={releaseAddress(repo(), release().tag)} dir="auto">
                      {release().name}
                    </a>
                  </h2>
                </ReleaseCard>
              </article>
            )}
          </For>
        </div>
      </Show>
      <Pages
        page={props.data.number}
        more={props.data.number * props.data.size < props.data.total}
        label={t.pages}
      />
    </Page>
  );
}

function None(props: { data: ReleasesData; to: string }) {
  const repo = () => props.data.repo;
  return (
    <section class="sheet empty no-releases on-scarlet">
      <h2 class="headline">{t.none}</h2>
      <p class="lead prose">{t.noneAbout}</p>
      <Show when={props.data.may_write && !repo().archived}>
        <Show
          when={!repo().empty}
          fallback={
            <p>{t.pushFirst({ link: (words) => <a href={repoAddress(repo())}>{words}</a> })}</p>
          }
        >
          <a class="button" href={props.to}>
            <Icon name="plus" />
            {t.create}
          </a>
        </Show>
        <a href={`${releasesAddress(repo())}/deleted`}>{t.toDeleted}</a>
      </Show>
    </section>
  );
}
