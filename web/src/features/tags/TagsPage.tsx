import * as branches from '#texts/branches';
import * as commits from '#texts/commits';
import * as t from '#texts/tags';
import { createSignal, For, Show } from 'solid-js';
import type { Repo } from '../../api/shapes';
import type { TagLine, TagsData } from '../../api/shapes-history';
import { commitAddress, encodePath, pointAddress, repoAddress, shortId } from '../../app/addresses';
import { useActions } from '../../app/actions';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Author } from '../../design/Avatar';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { Pages } from '../../design/Pages';
import { RowsShape } from '../../design/Shape';
import { Time } from '../../design/Time';
import { DeleteRef, mayChange, NewTag } from '../branches/RefDialogs';
import { SearchField } from '../branches/SearchField';
import { named } from '../commits/CommitRow';
import { releaseAddress, releasesAddress } from '../releases/addresses';
import '../commits/history.css';
import '../branches/refs.css';

/** `/{owner}/{repo}/tags` */
export default function TagsPage() {
  const page = usePage<TagsData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.title} />}>
      {(data) => <Tags data={data()} />}
    </Answered>
  );
}

function Tags(props: { data: TagsData }) {
  const repo = () => props.data.repo;
  const [isNew, setNew] = createSignal(false);
  const [gone, setGone] = createSignal<TagLine>();
  useActions(() =>
    mayChange(repo())
      ? [
          {
            words: t.create,
            group: `${repo().owner}/${repo().name}`,
            icon: 'plus',
            keys: 'n',
            run: () => setNew(true),
          },
        ]
      : [],
  );
  return (
    <Page title={t.title} heading="hidden">
      <div class="list-tools">
        <SearchField label={t.find} q={props.data.q} />
        <Show when={mayChange(repo())}>
          <button class="button" type="button" onClick={() => setNew(true)}>
            <Icon name="plus" />
            {t.create}
          </button>
        </Show>
      </div>
      <Show
        when={props.data.items.length > 0}
        fallback={
          <p class="lead prose">{props.data.q ? t.noneFound({ words: props.data.q }) : t.none}</p>
        }
      >
        <ul class="sheet ref-list">
          <For each={props.data.items} keyed={(tag) => tag.name}>
            {(tag) => <Row repo={repo()} tag={tag()} onDelete={() => setGone(tag())} />}
          </For>
        </ul>
      </Show>
      <Pages
        page={props.data.number}
        more={props.data.number * props.data.size < props.data.total}
        label={t.pages}
      />
      <Show when={isNew()}>
        <NewTag repo={repo()} onClose={() => setNew(false)} />
      </Show>
      <Show when={gone()}>
        {(tag) => (
          <DeleteRef
            repo={repo()}
            kind="tag"
            name={tag().name}
            commit={tag().commit?.id}
            onClose={() => setGone(undefined)}
          />
        )}
      </Show>
    </Page>
  );
}

function Row(props: { repo: Repo; tag: TagLine; onDelete: () => void }) {
  const archive = (end: string) =>
    `${repoAddress(props.repo)}/archive/refs/tags/${encodePath(props.tag.name)}${end}`;
  const who = () => props.tag.note?.tagger ?? props.tag.commit?.author;
  const when = () => props.tag.note?.tagged_at ?? props.tag.commit?.committed_at;
  return (
    <li>
      <div class="ref-main">
        <div class="ref-title">
          <span class="ref-label tag">
            <Icon name="tag" />
            <Show when={props.tag.commit} fallback={<bdi>{props.tag.name}</bdi>}>
              <a href={pointAddress(props.repo, { kind: 'tag', name: props.tag.name })}>
                <bdi>{props.tag.name}</bdi>
              </a>
            </Show>
          </span>
          <Show when={props.tag.release}>
            {(release) => (
              <a class="release-of-tag" href={releaseAddress(props.repo, props.tag.name)}>
                {release().draft
                  ? t.draftOf({ name: () => <bdi>{release().name}</bdi> })
                  : t.releaseOf({ name: () => <bdi>{release().name}</bdi> })}
              </a>
            )}
          </Show>
        </div>
        <Show when={props.tag.note?.message}>
          {(message) => (
            <p class="ref-note" dir="auto">
              {message()}
              {props.tag.note?.cut ? ' …' : ''}
            </p>
          )}
        </Show>
        <div class="ref-about">
          <Show when={who()}>{(who) => <Author of={named(who())} />}</Show>
          <Show when={when()}>{(when) => <Time at={when()} />}</Show>
          <Show when={props.tag.note?.signature}>
            <span title={commits.notChecked}>{t.signed}</span>
          </Show>
          <Show when={props.tag.commit} fallback={<span>{t.noCommit}</span>}>
            {(commit) => (
              <a class="ref-subject" href={commitAddress(props.repo, commit().id)} dir="auto">
                <code>{shortId(commit().id)}</code> {commit().subject}
              </a>
            )}
          </Show>
        </div>
      </div>
      <div class="tag-do">
        <Show when={props.tag.commit}>
          <Menu button={t.download} label={t.downloadName({ tag: props.tag.name })} align="end">
            {/* Files, which the browser itself has to fetch. */}
            <a href={archive('.zip')} rel="external" download="">
              {t.zip}
            </a>
            <a href={archive('.tar.gz')} rel="external" download="">
              {t.tarGz}
            </a>
          </Menu>
        </Show>
        <Show when={mayChange(props.repo) && props.repo.has.releases && !props.tag.release}>
          <a
            class="button quiet"
            href={`${releasesAddress(props.repo)}/new?${new URLSearchParams({ tag: props.tag.name })}`}
            aria-label={t.makeReleaseOf({ tag: props.tag.name })}
          >
            {t.makeRelease}
          </a>
        </Show>
        {/* The server keeps the tag of a published release. */}
        <Show when={mayChange(props.repo) && (!props.tag.release || props.tag.release.draft)}>
          <button
            class="icon-button"
            type="button"
            title={branches.deleteIt}
            aria-label={t.deleteName({ tag: props.tag.name })}
            onClick={() => props.onDelete()}
          >
            <Icon name="bin" />
          </button>
        </Show>
      </div>
    </li>
  );
}
