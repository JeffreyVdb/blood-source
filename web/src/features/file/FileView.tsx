import { useLocation, useNavigate } from '@solidjs/router';
import * as t from '#texts/file';
import * as lines from '#texts/lines';
import * as sizes from '#texts/sizes';
import * as repository from '#texts/repository';
import * as source from '#texts/source';
import { createSignal, Match, Show, Switch } from 'solid-js';
import { usePatience } from '../../api/patient';
import type { FileAnswer } from '../../api/shapes-source';
import { useActions } from '../../app/actions';
import { encodePath, placeAddress, pointName, repoAddress, shortId } from '../../app/addresses';
import { Awaited } from '../../app/Awaited';
import { Page } from '../../app/Page';
import { Code } from '../../design/Code';
import { CopyButton } from '../../design/CopyButton';
import { Dialog } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { readRange } from '../../design/lines';
import { toast } from '../../design/toast';
import { LastCommitLine } from '../source/LastCommitLine';
import { Markdown } from '../source/Markdown';
import { SourceTools } from '../source/SourceTools';
import { FileHead, isLarge, lastingAddress, rawAddress } from './FileHead';
import { filesShown, isWide, showFiles } from './files-shown';
import { FileTree } from './FileTree';
import { sizeInWords } from '../../app/size';
import './file.css';

/** A name, the same in every language. */
const HASH = 'SHA-256';

/** One file, with all others beside it. */
export default function FileView(props: { data: FileAnswer }) {
  const later = usePatience(
    () => props.data,
    ({ last }) => !last,
  );
  const location = useLocation();
  const navigate = useNavigate();
  const [drawer, setDrawer] = createSignal(false);
  const beside = () => isWide() && filesShown();
  const switchFiles = () => (isWide() ? showFiles(!filesShown()) : setDrawer(!drawer()));

  const isLasting = () => props.data.point.kind === 'commit';
  // The lines of a large file are not in Git, so no commit changed one of them.
  const hasText = () => props.data.file.code !== undefined && !isLarge(props.data.file);
  useActions(() => {
    const at = props.data;
    const group = lines.thisFile;
    return [
      {
        words: beside() ? t.hideFiles : t.showFiles,
        group,
        icon: 'sidebar',
        keys: 'f',
        run: switchFiles,
      },
      ...(hasText()
        ? [
            {
              words: t.showBlame,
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
              words: t.lastingLink,
              group,
              icon: 'link' as const,
              keys: 'y',
              run: () => {
                navigate(lastingAddress(at) + location.search + location.hash, {
                  replace: true,
                  scroll: false,
                });
                toast(t.addressStays({ id: shortId(at.point.commit) }));
              },
            },
          ]),
    ];
  });

  return (
    <Page
      title={source.titleOfPath({ path: props.data.path, point: pointName(props.data.point) })}
      heading="own"
    >
      <SourceTools
        repo={props.data.repo}
        point={props.data.point}
        path={props.data.path}
        link={props.data.link}
        start={
          <button
            class="icon-button files-button"
            type="button"
            aria-label={repository.files}
            title={beside() ? t.hideFiles : t.showFiles}
            aria-expanded={(isWide() ? filesShown() : drawer()) ? 'true' : 'false'}
            onClick={switchFiles}
          >
            <Icon name="sidebar" />
          </button>
        }
      />
      <div class={['file-page', { 'with-files': beside() }]}>
        <Show when={beside()}>
          <aside class="sheet files" aria-label={repository.files}>
            <FileTree repo={props.data.repo} point={props.data.point} path={props.data.path} />
          </aside>
        </Show>
        <div class="sheet code-sheet file-sheet">
          <Show
            when={props.data.last}
            fallback={
              <p class="last-commit-later muted" role="status">
                <Awaited later={later}>{t.lookingForLast}</Awaited>
              </p>
            }
          >
            {(last) => <LastCommitLine repo={props.data.repo} commit={last()} />}
          </Show>
          <Body data={props.data} />
        </div>
      </div>
      <Show when={drawer() && !isWide()}>
        <Dialog title={repository.files} kind="side" onClose={() => setDrawer(false)}>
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
          <nav class="segments" aria-label={source.showAs}>
            <a href={location.pathname} aria-current={asSource() ? undefined : 'true'}>
              {isDrawing() ? t.asPicture : t.asPreview}
            </a>
            <a
              href={`${location.pathname}?display=source`}
              aria-current={asSource() ? 'true' : undefined}
            >
              {t.asSource}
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
        <Match when={file().what === 'pointer' && file().pointer}>
          {(pointer) => (
            <>
              <div class="file-other pointer">
                <p>{t.inLfs({ strong: (words) => <strong>{words}</strong> })}</p>
                <dl class="named">
                  <div>
                    <dt>{t.size}</dt>
                    <dd class="num" title={sizes.bytes({ count: pointer().size })}>
                      {sizeInWords(pointer().size)}
                    </dd>
                  </div>
                  <div>
                    <dt>{HASH}</dt>
                    <dd>
                      <code>{pointer().sha256}</code>
                      <CopyButton label={t.copyHash} text={pointer().sha256} />
                    </dd>
                  </div>
                </dl>
                <p class="muted">{t.pointer}</p>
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
  const words = () => {
    const { format = '', width, height } = picture() ?? {};
    return width ? t.pictureSize({ format, width, height: height ?? 0 }) : format;
  };
  return (
    <figure class="picture">
      <Show when={failed() !== address()} fallback={<p class="panel">{t.pictureNotShown}</p>}>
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
      <figcaption class="num">{words()}</figcaption>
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
          <p>{t.isEmpty}</p>
        </Match>
        <Match when={file().what === 'binary'}>
          <p>{t.isBinary}</p>
          <Download data={props.data} />
        </Match>
        <Match when={file().what === 'large' || file().what === 'text'}>
          <p>{t.isLarge({ size: sizeInWords(file().size) })}</p>
          <Download data={props.data} />
        </Match>
        <Match when={file().target}>
          {(target) => (
            <>
              <p>
                {t.isLink({
                  target: () => (
                    <Show when={target().link !== null} fallback={<code>{target().text}</code>}>
                      <a href={`${at()}/${encodePath(props.data.point.name)}/${target().link}`}>
                        <code>{target().text}</code>
                      </a>
                    </Show>
                  ),
                })}
              </p>
              <Show when={target().link === null}>
                <p class="muted">{target().outside ? t.linkLeadsOutside : t.linkLeadsNowhere}</p>
              </Show>
            </>
          )}
        </Match>
        <Match when={file().what === 'submodule'}>
          <p>{t.isSubmodule}</p>
          <dl class="named">
            <div>
              <dt>{t.commit}</dt>
              <dd>
                <code>{file().id}</code>
                <CopyButton label={t.copyCommit} text={file().id} />
              </dd>
            </div>
            <div>
              <dt>{t.repository}</dt>
              <dd>
                <Show when={file().address} fallback={t.notNamed}>
                  {(address) => (
                    <>
                      <code>{address()}</code>
                      <CopyButton label={t.copyRepository} text={address()} />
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
        {t.download}
      </a>
    </p>
  );
}
