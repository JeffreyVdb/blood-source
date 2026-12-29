import type { JSX } from '@solidjs/web';
import * as common from '#texts/common';
import { setOverlay } from '../../app/overlay';
import { isPhone } from '../../design/media';
import * as t from '#texts/file';
import * as sizes from '#texts/sizes';
import { Show } from 'solid-js';
import type { AtFile, FileFacts } from '../../api/shapes-source';
import { placeAddress } from '../../app/addresses';
import { copyText } from '../../design/copy';
import { CopyButton } from '../../design/CopyButton';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { toast } from '../../design/toast';
import { sizeInWords } from '../../app/size';

/** Whether it is a file of Git LFS that the server has. Its lines are not those that Git has. */
export const isLarge = (file: FileFacts) => file.pointer !== null && file.what !== 'pointer';
/** The file as it is, from the server, and never a pointer in its place. Not a page of the interface. */
export const rawAddress = (at: AtFile) =>
  placeAddress(at.repo, at.point, at, isLarge(at.file) ? 'media' : 'raw');
/** The same file at this commit, whatever happens to the branch. */
export const lastingAddress = (at: AtFile, view: 'src' | 'blame' = 'src') =>
  placeAddress(at.repo, { kind: 'commit', name: at.point.commit }, at, view);

/** The text of a file as it was, line ends included. */
export function textOf(file: FileFacts): string {
  const text = file.code?.lines.join('\n') ?? '';
  return file.open_end || !text ? text : `${text}\n`;
}

/** What a file is, and what one can do with it. */
export function FileHead(props: {
  at: AtFile;
  view: 'src' | 'blame';
  /** Between the facts and the tools. */
  children?: JSX.Element;
}) {
  const file = () => props.at.file;
  const hasText = () => file().code !== undefined;
  const isBlob = () => file().kind === 'file' || file().kind === 'program';
  const name = () => props.at.path.slice(props.at.path.lastIndexOf('/') + 1);
  const copy = async (text: string, words: string) =>
    toast((await copyText(text)) ? words : t.notCopied);
  const Tools = (options: { menu: boolean }) => (
    <>
      <Show when={hasText() && !isLarge(file()) && (props.view !== 'blame' || !isPhone())}>
        <a
          class={options.menu ? undefined : 'tool'}
          href={placeAddress(
            props.at.repo,
            props.at.point,
            props.at,
            props.view === 'blame' ? 'src' : 'blame',
          )}
        >
          <Icon name={props.view === 'blame' ? 'file' : 'blame'} />
          {props.view === 'blame' ? t.toFile : t.toBlame}
        </a>
      </Show>
      <a
        class={options.menu ? undefined : 'tool'}
        href={placeAddress(props.at.repo, props.at.point, props.at, 'commits')}
      >
        <Icon name="history" />
        {t.history}
      </a>
      <Show when={isBlob()}>
        <a class={options.menu ? undefined : 'tool'} href={rawAddress(props.at)} rel="external">
          {t.raw}
        </a>
        <a
          class={options.menu ? undefined : 'icon-button'}
          href={rawAddress(props.at)}
          download={name()}
          aria-label={t.download}
          title={t.download}
        >
          <Icon name="download" />
          <Show when={options.menu}>{t.download}</Show>
        </a>
      </Show>
    </>
  );
  return (
    <div class="file-head">
      <Facts file={file()} />
      {props.children}
      <div class="file-tools">
        <Show when={isPhone() && props.view === 'blame'}>
          <a class="tool" href={placeAddress(props.at.repo, props.at.point, props.at, 'src')}>
            {t.toFile}
          </a>
        </Show>
        <Show when={!isPhone()}>
          <Tools menu={false} />
        </Show>
        <Show when={isBlob() && hasText()}>
          <CopyButton label={t.copyContents} text={textOf(file())} />
        </Show>
        <Menu
          class="icon-button"
          kind="list"
          align="end"
          label={t.more}
          button={<Icon name="more" />}
        >
          {(close) => (
            <>
              <Show when={isPhone()}>
                <Tools menu />
              </Show>
              <Show when={hasText()}>
                <button
                  type="button"
                  onClick={() => {
                    close();
                    setOverlay('font');
                  }}
                >
                  <Icon name="gear" />
                  {common.codeFont}
                </button>
              </Show>
              <button
                type="button"
                onClick={() => {
                  close();
                  void copy(props.at.path, t.pathIsCopied);
                }}
              >
                <Icon name="copy" />
                {t.copyPath}
              </button>
              <button
                type="button"
                onClick={() => {
                  close();
                  const lines = window.location.hash;
                  const address = lastingAddress(props.at, props.view) + lines;
                  void copy(window.location.origin + address, t.linkIsCopied);
                }}
              >
                <Icon name="link" />
                {t.copyLink}
              </button>
              <Show when={isLarge(file())}>
                <a
                  href={placeAddress(props.at.repo, props.at.point, props.at, 'raw')}
                  rel="external"
                >
                  <Icon name="file" />
                  {t.showPointer}
                </a>
              </Show>
            </>
          )}
        </Menu>
      </div>
    </div>
  );
}

function Facts(props: { file: FileFacts }) {
  const isText = () => props.file.what === 'text';
  return (
    <ul class="file-facts">
      <Show when={isText() && props.file.language}>
        <li>
          <strong>{props.file.language}</strong>
        </li>
      </Show>
      <Show when={isText()}>
        <li class="num">{t.lines({ count: props.file.lines })}</li>
      </Show>
      <Show when={props.file.kind !== 'submodule' && props.file.kind !== 'link'}>
        <li class="num" title={sizes.bytes({ count: props.file.size })}>
          {sizeInWords(props.file.size)}
        </li>
      </Show>
      <Show when={isLarge(props.file)}>
        <li title={t.largeFileMore}>{t.largeFile}</li>
      </Show>
      <Show when={props.file.kind === 'program'}>
        <li title={t.mode({ mode: props.file.mode })}>{t.program}</li>
      </Show>
      <Show when={isText() && props.file.encoding !== 'UTF-8'}>
        <li>{props.file.encoding}</li>
      </Show>
      <Show when={isText() && props.file.crlf}>
        <li>{t.crlf}</li>
      </Show>
      <Show when={isText() && props.file.open_end}>
        <li>{t.openEnd}</li>
      </Show>
    </ul>
  );
}
