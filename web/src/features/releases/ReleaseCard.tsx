import { For, Show, type ParentProps } from 'solid-js';
import * as t from '#texts/releases';
import type { Repo } from '../../api/shapes';
import type { Release } from '../../api/shapes-releases';
import { commitAddress, encodePath, pointAddress, repoAddress, shortId } from '../../app/addresses';
import { sizeInWords } from '../../app/size';
import { Author } from '../../design/Avatar';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { named } from '../commits/CommitRow';
import { RenderedText } from '../discussion/RenderedText';
import { WritingIcon } from '../discussion/WritingIcon';
import { assetAddress, editAddress } from './addresses';
import '../commits/history.css';
import './releases.css';

/** A white cell with a violet nucleus: a release, as `ui/vessel.js` draws it in the graph of the commits. */
export function ReleaseCell() {
  return (
    <svg class="release-cell" viewBox="-13 -13 26 26" aria-hidden="true">
      <path d="M11.5 0C11.5 1.7 9.7 3.4 8.6 5C7.6 6.6 6.9 8.6 5.5 9.4C4 10.3 1.9 10 0 10.1C-1.9 10.2 -4.2 10.8 -5.8 10C-7.4 9.3 -8.6 7.2 -9.5 5.5C-10.4 3.8 -11.1 1.8 -11 0C-10.9 -1.8 -9.8 -3.6 -8.9 -5.1C-7.9 -6.6 -6.7 -8.1 -5.2 -9.1C-3.8 -10.1 -1.7 -11.1 0 -11.1C1.7 -11.1 3.7 -10 5.2 -8.9C6.6 -7.9 7.7 -6.5 8.7 -5C9.8 -3.6 11.5 -1.7 11.5 0Z" />
      <circle cx="-3.3" cy="-1.1" r="3.3" />
      <circle cx="2.2" cy="-3.1" r="3.1" />
      <circle cx="1.8" cy="2.6" r="3.3" />
    </svg>
  );
}

/** What kind of release it is, if it is not simply one of several. */
export function Kind(props: { release: Pick<Release, 'draft' | 'prerelease'>; latest?: boolean }) {
  return (
    <>
      <Show when={props.release.draft}>
        <span class="pill draft">
          <Icon name="lock" />
          {t.draft}
        </span>
      </Show>
      <Show when={props.release.prerelease}>
        <span class="label">{t.prerelease}</span>
      </Show>
      <Show when={props.latest}>
        <span class="pill release">
          <Icon name="check" />
          {t.latest}
        </span>
      </Show>
    </>
  );
}

/** A release with its notes and files. Its name comes as `children`, because it is the heading of a page or of a part of one. */
export function ReleaseCard(
  props: ParentProps<{ repo: Repo; release: Release; latest: boolean; mayWrite: boolean }>,
) {
  const isWritable = () => props.mayWrite && !props.repo.archived;
  return (
    <>
      <header class="release-head">
        <ReleaseCell />
        <div class="release-names">
          {props.children}
          <Kind release={props.release} latest={props.latest} />
        </div>
        <Show when={isWritable()}>
          <a
            class="button quiet"
            href={editAddress(props.repo, props.release.tag)}
            aria-label={t.editThis({ name: props.release.name })}
          >
            {t.edit}
          </a>
        </Show>
        <About repo={props.repo} release={props.release} />
      </header>
      <Show when={props.release.html}>
        <div class="release-notes">
          <RenderedText html={props.release.html} />
        </div>
      </Show>
      <Files repo={props.repo} release={props.release} />
    </>
  );
}

function About(props: { repo: Repo; release: Release }) {
  const tag = () => (
    <span class="ref-label tag">
      <Icon name="tag" />
      <Show when={props.release.commit} fallback={<bdi>{props.release.tag}</bdi>}>
        <a href={pointAddress(props.repo, { kind: 'tag', name: props.release.tag })}>
          <bdi>{props.release.tag}</bdi>
        </a>
      </Show>
    </span>
  );
  return (
    <div class="release-about">
      {tag()}
      <Show when={props.release.commit}>
        {(id) => (
          <a href={commitAddress(props.repo, id())}>
            <code>{shortId(id())}</code>
          </a>
        )}
      </Show>
      <Author of={named(props.release.author)} />
      <span>
        {props.release.draft
          ? t.savedAt({ time: () => <Time at={props.release.at} /> })
          : t.publishedAt({ time: () => <Time at={props.release.at} /> })}
      </span>
      <Show when={STATES[props.release.tag_state]}>
        {(words) => (
          <p class="release-tag-state">
            <Icon name="issue" />
            {words()}
          </p>
        )}
      </Show>
      <Show when={props.release.lost_files}>
        {(count) => (
          <p class="release-tag-state">
            <Icon name="issue" />
            {t.lostFiles({ count: count() })}
          </p>
        )}
      </Show>
    </div>
  );
}

const STATES: Partial<Record<Release['tag_state'], string>> = {
  moved: t.tagMoved,
  gone: t.tagGone,
  'to-make': t.tagToMake,
};

// Names of formats, the same in every language.
const ZIP = '.zip';
const TAR_GZ = '.tar.gz';

function Files(props: { repo: Repo; release: Release }) {
  // With its whole name, because a branch can be called the same.
  const archive = (end: string) =>
    `${repoAddress(props.repo)}/archive/refs/tags/${encodePath(props.release.tag)}${end}`;
  const hasArchives = () => props.release.commit !== null && !props.release.hide_archives;
  return (
    <Show when={props.release.assets.length > 0 || hasArchives()}>
      <section class="release-files" aria-label={t.filesOf({ name: props.release.name })}>
        <ul class="rows">
          <For each={props.release.assets} keyed={(file) => file.id}>
            {(file) => (
              <li>
                <WritingIcon name="attach" />
                {/* A file, which the browser itself has to fetch. */}
                <a
                  class="file-name"
                  href={assetAddress(props.repo, props.release.tag, file().name)}
                  rel="external"
                  download=""
                >
                  <bdi>{file().name}</bdi>
                </a>
                <span class="end small num">
                  <span class="file-downloads">{t.downloads({ count: file().downloads })}</span>
                  <span class="file-size">{sizeInWords(file().size)}</span>
                </span>
              </li>
            )}
          </For>
          <Show when={hasArchives()}>
            <li>
              <Icon name="folder" />
              <span class="file-name">{t.source}</span>
              <span class="end small release-archives">
                <a href={archive(ZIP)} rel="external" download="" aria-label={t.sourceZip}>
                  {ZIP}
                </a>
                <a href={archive(TAR_GZ)} rel="external" download="" aria-label={t.sourceTarGz}>
                  {TAR_GZ}
                </a>
              </span>
            </li>
          </Show>
        </ul>
      </section>
    </Show>
  );
}
