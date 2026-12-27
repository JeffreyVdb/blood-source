import { useLocation, useNavigate } from '@solidjs/router';
import { createSignal, Match, Show, Switch } from 'solid-js';
import type { FileAnswer } from '../../api/shapes-source';
import { useActions } from '../../app/actions';
import { encodePath, placeAddress, pointName, repoAddress, shortId } from '../../app/addresses';
import { Page } from '../../app/Page';
import { Code } from '../../design/Code';
import { CopyButton } from '../../design/CopyButton';
import { Dialog } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { readRange } from '../../design/lines';
import { toast } from '../../design/toast';
import { useLastCommitLater } from '../source/later';
import { LastCommitLine } from '../source/LastCommitLine';
import { Markdown } from '../source/Markdown';
import { SourceTools } from '../source/SourceTools';
import { FileHead, lastingAddress, rawAddress } from './FileHead';
import { filesShown, isWide, showFiles } from './files-shown';
import { FileTree } from './FileTree';
import { sizeInWords } from '../../app/size';
import './file.css';

/** One file, with all others beside it. */
export default function FileView(props: { data: FileAnswer }) {
  useLastCommitLater(() => props.data);
  const location = useLocation();
  const navigate = useNavigate();
  const [drawer, setDrawer] = createSignal(false);
  const beside = () => isWide() && filesShown();
  const switchFiles = () => (isWide() ? showFiles(!filesShown()) : setDrawer(!drawer()));

  const isLasting = () => props.data.point.kind === 'commit';
  const hasText = () => props.data.file.code !== undefined;
  useActions(() => {
    const at = props.data;
    const group = 'This file';
    return [
      {
        words: beside() ? 'Hide the files' : 'Show the files',
        group,
        icon: 'sidebar',
        keys: 'f',
        run: switchFiles,
      },
      ...(hasText()
        ? [
            {
              words: 'Who changed what (blame)',
              group,
              icon: 'blame' as const,
              keys: 'b',
              to: placeAddress(at.repo, at.point, at, 'blame'),
            },
          ]
        : []),
      ...(isLasting()
        ? []
        : [
            {
              words: 'Permanent link to this commit',
              group,
              icon: 'link' as const,
              keys: 'y',
              run: () => {
                navigate(lastingAddress(at) + location.search + location.hash, {
                  replace: true,
                  scroll: false,
                });
                toast(`The address now stays with commit ${shortId(at.point.commit)}.`);
              },
            },
          ]),
    ];
  });

  return (
    <Page title={`${props.data.path} at ${pointName(props.data.point)}`} heading="own">
      <SourceTools
        repo={props.data.repo}
        point={props.data.point}
        path={props.data.path}
        link={props.data.link}
        start={
          <button
            class="icon-button files-button"
            type="button"
            aria-label="Files"
            title={beside() ? 'Hide the files' : 'Show the files'}
            aria-expanded={(isWide() ? filesShown() : drawer()) ? 'true' : 'false'}
            onClick={switchFiles}
          >
            <Icon name="sidebar" />
          </button>
        }
      />
      <div class={['file-page', { 'with-files': beside() }]}>
        <Show when={beside()}>
          <aside class="sheet files" aria-label="Files">
            <FileTree repo={props.data.repo} point={props.data.point} path={props.data.path} />
          </aside>
        </Show>
        <div class="sheet code-sheet file-sheet">
          <Show
            when={props.data.last}
            fallback={<p class="last-commit-later muted">Looking for the last commit…</p>}
          >
            {(last) => <LastCommitLine repo={props.data.repo} commit={last()} />}
          </Show>
          <Body data={props.data} />
        </div>
      </div>
      <Show when={drawer() && !isWide()}>
        <Dialog title="Files" kind="side" onClose={() => setDrawer(false)}>
          <FileTree
            repo={props.data.repo}
            point={props.data.point}
            path={props.data.path}
            tall
            onPick={() => setDrawer(false)}
          />
        </Dialog>
      </Show>
    </Page>
  );
}

/** What can be seen in two ways: drawings, and Markdown. A link to lines means its source. */
function Body(props: { data: FileAnswer }) {
  const location = useLocation();
  const file = () => props.data.file;
  const isDrawing = () => file().what === 'text' && file().picture !== null;
  const hasTwo = () => (props.data.html !== undefined || isDrawing()) && file().code !== undefined;
  const asSource = () =>
    !hasTwo() ||
    new URLSearchParams(location.search).get('display') === 'source' ||
    readRange(location.hash) !== undefined;
  return (
    <>
      <FileHead at={props.data} view="src">
        <Show when={hasTwo()}>
          <nav class="segments" aria-label="Show as">
            <a href={location.pathname} aria-current={asSource() ? undefined : 'true'}>
              {isDrawing() ? 'Picture' : 'Preview'}
            </a>
            <a
              href={`${location.pathname}?display=source`}
              aria-current={asSource() ? 'true' : undefined}
            >
              Source
            </a>
          </nav>
        </Show>
      </FileHead>
      <Switch fallback={<Other data={props.data} />}>
        <Match when={!asSource() && props.data.html !== undefined}>
          <Markdown html={props.data.html ?? ''} images={props.data.images} />
        </Match>
        <Match when={file().what === 'picture' || (isDrawing() && !asSource())}>
          <PictureView data={props.data} />
        </Match>
        <Match when={file().pointer}>
          {(pointer) => (
            <>
              <div class="file-other pointer">
                <p>
                  <strong>Stored with Git LFS.</strong> Blood Source does not have the file itself.
                </p>
                <dl class="named">
                  <div>
                    <dt>Size</dt>
                    <dd class="num" title={`${pointer().size.toLocaleString('en-GB')} bytes`}>
                      {sizeInWords(pointer().size)}
                    </dd>
                  </div>
                  <div>
                    <dt>SHA-256</dt>
                    <dd>
                      <code>{pointer().sha256}</code>
                      <CopyButton label="Copy the hash" text={pointer().sha256} />
                    </dd>
                  </div>
                </dl>
                <p class="muted">This is the pointer that the repository has in its place:</p>
              </div>
              <Show when={file().code}>
                {(code) => <Code code={code()} label={props.data.path} />}
              </Show>
            </>
          )}
        </Match>
        <Match when={file().code}>{(code) => <Code code={code()} label={props.data.path} />}</Match>
      </Switch>
    </>
  );
}

function PictureView(props: { data: FileAnswer }) {
  const [failed, setFailed] = createSignal('');
  const address = () => placeAddress(props.data.repo, props.data.point, props.data, 'media');
  const picture = () => props.data.file.picture;
  const name = () => props.data.path.slice(props.data.path.lastIndexOf('/') + 1);
  return (
    <figure class="picture">
      <Show
        when={failed() !== address()}
        fallback={<p class="panel">The browser can't show this picture.</p>}
      >
        <div class="picture-ground">
          <img
            src={address()}
            alt={name()}
            width={picture()?.width ?? undefined}
            height={picture()?.height ?? undefined}
            onError={() => setFailed(address())}
          />
        </div>
      </Show>
      <figcaption class="num">
        {picture()?.format}
        <Show when={picture()?.width}>
          , {picture()?.width?.toLocaleString('en-GB')} ×{' '}
          {picture()?.height?.toLocaleString('en-GB')} pixels
        </Show>
      </figcaption>
    </figure>
  );
}

/** Everything that has no text to show: what it is, and what one can do about it. */
function Other(props: { data: FileAnswer }) {
  const file = () => props.data.file;
  const at = () => `${repoAddress(props.data.repo)}/src/${props.data.point.kind}`;
  return (
    <div class="file-other">
      <Switch>
        <Match when={file().what === 'empty'}>
          <p>This file is empty.</p>
        </Match>
        <Match when={file().what === 'binary'}>
          <p>This file is not text, so it can't be shown here.</p>
          <Download data={props.data} />
        </Match>
        <Match when={file().what === 'large' || file().what === 'text'}>
          <p>This file is too large to show here: {sizeInWords(file().size)}.</p>
          <Download data={props.data} />
        </Match>
        <Match when={file().target}>
          {(target) => (
            <>
              <p>
                This is a symbolic link to{' '}
                <Show when={target().link !== null} fallback={<code>{target().text}</code>}>
                  <a href={`${at()}/${encodePath(props.data.point.name)}/${target().link}`}>
                    <code>{target().text}</code>
                  </a>
                </Show>
                .
              </p>
              <Show when={target().link === null}>
                <p class="muted">
                  {target().outside
                    ? 'That is outside this repository.'
                    : 'There is nothing at that path.'}
                </p>
              </Show>
            </>
          )}
        </Match>
        <Match when={file().what === 'submodule'}>
          <p>This is a submodule: another repository, at one of its commits.</p>
          <dl class="named">
            <div>
              <dt>Commit</dt>
              <dd>
                <code>{file().id}</code>
                <CopyButton label="Copy the id of the commit" text={file().id} />
              </dd>
            </div>
            <div>
              <dt>Repository</dt>
              <dd>
                <Show when={file().address} fallback="Not named in .gitmodules">
                  {(address) => (
                    <>
                      <code>{address()}</code>
                      <CopyButton label="Copy the address of the repository" text={address()} />
                    </>
                  )}
                </Show>
              </dd>
            </div>
          </dl>
        </Match>
      </Switch>
    </div>
  );
}

function Download(props: { data: FileAnswer }) {
  return (
    <p>
      <a class="button" href={rawAddress(props.data)} download="">
        <Icon name="download" />
        Download
      </a>
    </p>
  );
}
