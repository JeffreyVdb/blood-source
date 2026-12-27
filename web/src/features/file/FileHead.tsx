import type { JSX } from '@solidjs/web';
import { Show } from 'solid-js';
import type { CommitLine, Repo } from '../../api/shapes';
import type { AtFile, FileFacts } from '../../api/shapes-source';
import { commitAddress, placeAddress, shortId } from '../../app/addresses';
import { Author } from '../../design/Avatar';
import { copyText } from '../../design/copy';
import { CopyButton } from '../../design/CopyButton';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { Time } from '../../design/Time';
import { toast } from '../../design/toast';
import { sizeInWords } from './words';

/** The file as it is, from the server. Not a page of the interface. */
export const rawAddress = (at: AtFile) => placeAddress(at.repo, at.point, at, 'raw');
/** The same file at this commit, whatever happens to the branch. */
export const lastingAddress = (at: AtFile, view: 'src' | 'blame' = 'src') =>
  placeAddress(at.repo, { kind: 'commit', name: at.point.commit }, at, view);

/** The text of a file as it was, line ends included. */
export function textOf(file: FileFacts): string {
  const text = file.code?.lines.join('\n') ?? '';
  return file.open_end || !text ? text : `${text}\n`;
}

/** The commit that changed something last, on one line. */
export function LastCommitLine(props: { repo: Repo; commit: CommitLine }) {
  const address = () => commitAddress(props.repo, props.commit.id);
  return (
    <header class="last-commit">
      <Author of={props.commit.author} />
      <a class="last-subject" href={address()}>
        {props.commit.subject}
      </a>
      <span class="last-when">
        <a class="last-id" href={address()}>
          <span class="sr">Commit </span>
          <code>{shortId(props.commit.id)}</code>
        </a>
        <Time at={props.commit.committed_at} />
      </span>
    </header>
  );
}

/** What a file is, and what one can do with it. */
export function FileHead(props: {
  at: AtFile;
  view: 'src' | 'blame';
  /** Between the facts and the tools. */
  children?: JSX.Element;
}) {
  const file = () => props.at.file;
  const hasText = () => file().what === 'text' && file().code !== undefined;
  const isBlob = () => file().kind === 'file' || file().kind === 'program';
  const name = () => props.at.path.slice(props.at.path.lastIndexOf('/') + 1);
  const copy = async (text: string, words: string) =>
    toast((await copyText(text)) ? words : 'The browser did not allow copying.');
  return (
    <div class="file-head">
      <Facts file={file()} />
      {props.children}
      <div class="file-tools">
        <Show when={hasText()}>
          <a
            class="tool"
            href={placeAddress(
              props.at.repo,
              props.at.point,
              props.at,
              props.view === 'blame' ? 'src' : 'blame',
            )}
          >
            <Icon name={props.view === 'blame' ? 'file' : 'blame'} />
            {props.view === 'blame' ? 'File' : 'Blame'}
          </a>
        </Show>
        <a class="tool" href={placeAddress(props.at.repo, props.at.point, props.at, 'commits')}>
          <Icon name="history" />
          History
        </a>
        <Show when={isBlob()}>
          <a class="tool" href={rawAddress(props.at)} rel="external">
            Raw
          </a>
          <Show when={hasText()}>
            <CopyButton label="Copy the contents" text={textOf(file())} />
          </Show>
          <a
            class="icon-button"
            href={rawAddress(props.at)}
            download={name()}
            aria-label="Download"
            title="Download"
          >
            <Icon name="download" />
          </a>
        </Show>
        <Menu
          class="icon-button"
          kind="list"
          align="end"
          label="More about this file"
          button={<Icon name="more" />}
        >
          {(close) => (
            <>
              <button
                type="button"
                onClick={() => {
                  close();
                  void copy(props.at.path, 'The path is copied.');
                }}
              >
                <Icon name="copy" />
                Copy the path
              </button>
              <button
                type="button"
                onClick={() => {
                  close();
                  const lines = window.location.hash;
                  const address = lastingAddress(props.at, props.view) + lines;
                  void copy(window.location.origin + address, 'The permanent link is copied.');
                }}
              >
                <Icon name="link" />
                Copy a permanent link
              </button>
            </>
          )}
        </Menu>
      </div>
    </div>
  );
}

function Facts(props: { file: FileFacts }) {
  const lines = () => props.file.lines;
  const isText = () => props.file.what === 'text';
  return (
    <ul class="file-facts">
      <Show when={isText() && props.file.language}>
        <li>
          <strong>{props.file.language}</strong>
        </li>
      </Show>
      <Show when={isText()}>
        <li class="num">
          {lines().toLocaleString('en-GB')} {lines() === 1 ? 'line' : 'lines'}
        </li>
      </Show>
      <Show when={props.file.kind !== 'submodule' && props.file.kind !== 'link'}>
        <li class="num" title={`${props.file.size.toLocaleString('en-GB')} bytes`}>
          {sizeInWords(props.file.size)}
        </li>
      </Show>
      <li>
        <Show when={props.file.kind === 'program'} fallback={<span class="sr">Mode </span>}>
          Program{' '}
        </Show>
        <code title="The mode in Git">{props.file.mode}</code>
      </li>
      <Show when={isText() && props.file.encoding !== 'UTF-8'}>
        <li>{props.file.encoding}</li>
      </Show>
      <Show when={isText() && props.file.crlf}>
        <li>Windows line ends</li>
      </Show>
      <Show when={isText() && props.file.open_end}>
        <li>No line break at the end</li>
      </Show>
    </ul>
  );
}
