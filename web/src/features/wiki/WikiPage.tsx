import { useLocation } from '@solidjs/router';
import type { JSX } from '@solidjs/web';
import { createSignal, For, lazy, Loading, Match, Show, Switch } from 'solid-js';
import * as t from '#texts/wiki';
import type { CommitLine } from '../../api/shapes';
import type { WikiData, WikiShown } from '../../api/shapes-wiki';
import { useActions, type Action } from '../../app/actions';
import { shortId } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Heading, Page } from '../../app/Page';
import { sizeInWords } from '../../app/size';
import { usePage } from '../../app/use-page';
import { Author } from '../../design/Avatar';
import { Empty } from '../../design/Empty';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { TextShape } from '../../design/Shape';
import { Time } from '../../design/Time';
import { named } from '../commits/CommitRow';
import { CloneAddress } from '../repository/ClonePanel';
import { Markdown } from '../source/Markdown';
import { FOOTER, HOME, SIDEBAR, wikiAddress } from './api';
import { History, List } from './Lists';
import './wiki.css';

/** Most people only read. */
const WritePage = lazy(() => import('./WritePage'));
const DeletePage = lazy(() => import('./DeletePage'));

/** `/{owner}/{repo}/wiki/...` */
export default function WikiPage() {
  const page = usePage<WikiData>();
  return (
    <Answered page={page()} waiting={<TextShape title={t.title} />}>
      {(data) => (
        <Switch>
          <Match when={data().view === 'page' ? data().shown : undefined}>
            {(shown) => <Read data={data()} shown={shown()} />}
          </Match>
          <Match when={isWriting(data())}>
            <Loading fallback={<TextShape title={t.title} />}>
              <WritePage data={data()} />
            </Loading>
          </Match>
          <Match when={data().view === 'pages'}>
            <List data={data()} />
          </Match>
          <Match when={data().view === 'history'}>
            <History data={data()} />
          </Match>
          <Match when={data().view === 'file' ? data().file : undefined}>
            {(file) => <File data={data()} file={file()} />}
          </Match>
          <Match when={data().view === 'missing'}>
            <Missing data={data()} />
          </Match>
          <Match when={data().view === 'empty'}>
            <Begin data={data()} />
          </Match>
        </Switch>
      )}
    </Answered>
  );
}

const isWriting = ({ view }: WikiData) => view === 'edit' || view === 'new';

function Read(props: { data: WikiData; shown: WikiShown }) {
  const repo = () => props.data.repo;
  const to = (action?: '_edit' | '_revision') => wikiAddress(repo(), props.shown.link, { action });
  const mayChange = () => props.data.may_write && !props.data.at;
  /** What cannot be shown here cannot be changed here either. */
  const mayEdit = () => mayChange() && props.shown.html !== null;
  const [isDeleting, setDeleting] = createSignal(false);
  useActions(() => {
    const group = `${repo().owner}/${repo().name}`;
    const all: Action[] = [
      { words: t.allPages, group, icon: 'wiki', to: wikiAddress(repo(), '_pages') },
      { words: t.history, group, icon: 'history', to: to('_revision') },
    ];
    if (mayChange())
      all.unshift({ words: t.edit, group, icon: 'file', keys: 'e', to: to('_edit') });
    if (props.data.may_write)
      all.push({
        words: t.newPage,
        group,
        icon: 'plus',
        keys: 'n',
        to: wikiAddress(repo(), '_new'),
      });
    return all;
  });
  return (
    <Page title={props.shown.title} heading="own">
      <div class="wiki-head">
        <Heading class="page-title">
          <bdi>{props.shown.title}</bdi>
        </Heading>
        <div class="wiki-tools">
          <Show when={mayEdit()}>
            <a class="button" href={to('_edit')}>
              {t.edit}
            </a>
          </Show>
          <a class="button quiet" href={to('_revision')}>
            <Icon name="history" />
            {t.history}
          </a>
          <Show when={props.data.may_write}>
            <a class="button quiet" href={wikiAddress(repo(), '_new')}>
              <Icon name="plus" />
              {t.newPage}
            </a>
          </Show>
          <Menu
            class="icon-button"
            kind="panel"
            align="end"
            label={t.more}
            title={t.more}
            button={<Icon name="more" />}
          >
            {(close) => (
              <>
                <p>
                  <strong>{t.clone}</strong>
                </p>
                <CloneAddress repo={cloned(props.data)} />
                <Show when={mayChange()}>
                  <button
                    class="button quiet"
                    type="button"
                    onClick={() => {
                      close();
                      setDeleting(true);
                    }}
                  >
                    <Icon name="bin" />
                    {t.deletePage}
                  </button>
                </Show>
              </>
            )}
          </Menu>
        </div>
      </div>
      <Show when={props.data.at}>
        {(at) => (
          <p class="notice">
            <Icon name="history" />
            <span>
              {t.earlier({
                id: () => <code>{shortId(at())}</code>,
                link: (words) => <a href={to()}>{words}</a>,
              })}
            </span>
          </p>
        )}
      </Show>
      <div class="beside wiki">
        <div class="stack">
          <article class="sheet wiki-text">
            <Show
              when={props.shown.html !== null}
              fallback={<p class="muted">{t.notShown({ size: sizeInWords(props.shown.size) })}</p>}
            >
              <Show when={props.shown.html} fallback={<p class="muted">{t.noText}</p>}>
                {(html) => <Markdown html={html()} images={props.data.images} />}
              </Show>
            </Show>
          </article>
          <Show when={props.shown.last}>{(last) => <LastChange of={last()} />}</Show>
          <Show when={props.data.footer}>
            {(html) => (
              <footer class="wiki-footer">
                <Markdown html={html()} images={props.data.images} />
                <EditPart data={props.data} link={FOOTER} words={t.editFooter} />
              </footer>
            )}
          </Show>
        </div>
        <Beside data={props.data} current={props.shown.link} />
      </div>
      <Loading fallback={null}>
        <Show when={isDeleting()}>
          <DeletePage repo={repo()} page={props.shown} onClose={() => setDeleting(false)} />
        </Show>
      </Loading>
    </Page>
  );
}

/** What the box for addresses needs to know, with the addresses of the wiki. */
const cloned = ({ repo, clone_http, clone_ssh }: WikiData) => ({ ...repo, clone_http, clone_ssh });

function LastChange(props: { of: CommitLine }) {
  return (
    <p class="wiki-last muted">
      {t.lastChanged({
        person: () => <Author of={named(props.of.author)} />,
        time: () => <Time at={props.of.committed_at} />,
      })}
    </p>
  );
}

function EditPart(props: { data: WikiData; link: string; words: string }) {
  return (
    <Show when={props.data.may_write && !props.data.at}>
      <p class="small">
        <a href={wikiAddress(props.data.repo, props.link, { action: '_edit' })}>{props.words}</a>
      </p>
    </Show>
  );
}

/** What somebody wrote to stand beside every page, and the pages by name. */
function Beside(props: { data: WikiData; current?: string }) {
  return (
    <aside class="stack wiki-beside">
      <Show when={props.data.sidebar}>
        {(html) => (
          <section aria-label={t.sidebar}>
            <Markdown html={html()} images={props.data.images} />
            <EditPart data={props.data} link={SIDEBAR} words={t.editSidebar} />
          </section>
        )}
      </Show>
      <Show when={props.data.total > 0}>
        <nav aria-label={t.pages}>
          <h2 class="title">{t.pages}</h2>
          <ul class="wiki-pages">
            <For each={props.data.titles} keyed={(one) => one.link}>
              {(one) => (
                <li>
                  <a
                    href={wikiAddress(props.data.repo, one().link)}
                    aria-current={one().link === props.current ? 'page' : undefined}
                  >
                    <bdi>{one().title}</bdi>
                  </a>
                </li>
              )}
            </For>
          </ul>
          <p class="small">
            <a href={wikiAddress(props.data.repo, '_pages')}>
              {t.allOf({ count: props.data.total })}
            </a>
          </p>
        </nav>
      </Show>
    </aside>
  );
}

/** The first page has not been written yet. */
function Begin(props: { data: WikiData }) {
  const repo = () => props.data.repo;
  return (
    <Page title={t.title} heading="hidden">
      <Empty title={t.emptyTitle}>
        <p class="lead prose">{props.data.may_write ? t.emptyAbout : t.emptyForReaders}</p>
        <Show when={props.data.may_write}>
          <p>
            <a class="button" href={wikiAddress(repo(), HOME, { action: '_new' })}>
              {t.writeFirst}
            </a>
          </p>
        </Show>
      </Empty>
      <Show when={props.data.may_write}>
        <div class="stack wiki-push">
          <p>{t.orPush}</p>
          <CloneAddress repo={cloned(props.data)} />
        </div>
      </Show>
    </Page>
  );
}

function Missing(props: { data: WikiData }) {
  const location = useLocation();
  return (
    <Around data={props.data} title={props.data.name}>
      <p class="lead prose">{props.data.at ? t.notThen : t.missing}</p>
      <Show when={props.data.may_write && !props.data.at}>
        <p>
          <a class="button" href={`${location.pathname}?action=_new`}>
            {t.writeIt}
          </a>
        </p>
      </Show>
      <Show when={props.data.history?.commits.length}>
        <p>
          <a href={`${location.pathname}?action=_revision`}>{t.wasThere}</a>
        </p>
      </Show>
    </Around>
  );
}

/** Something in the wiki that is no page, such as a picture. */
function File(props: { data: WikiData; file: string }) {
  const to = () => `${wikiAddress(props.data.repo)}/raw/${props.file}`;
  return (
    <Around data={props.data} title={props.data.name}>
      <Show when={/\.(png|jpe?g|gif|webp|avif|svg)$/i.test(props.file)}>
        <img class="wiki-picture" src={to()} alt={props.data.name} />
      </Show>
      <p>
        <a class="button quiet" href={to()} rel="external">
          <Icon name="file" />
          {t.openFile}
        </a>
      </p>
    </Around>
  );
}

function Around(props: { data: WikiData; title: string; children: JSX.Element }) {
  return (
    <Page title={props.title}>
      <div class="beside wiki">
        <div class="stack">{props.children}</div>
        <Beside data={props.data} />
      </div>
    </Page>
  );
}
