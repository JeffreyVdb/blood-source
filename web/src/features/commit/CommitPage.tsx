import * as t from '#texts/commit';
import * as commits from '#texts/commits';
import * as changes from '#texts/diff';
import { useLocation } from '@solidjs/router';
import { createMemo, For, lazy, Loading, Show } from 'solid-js';
import { usePatience, type Later } from '../../api/patient';
import type { Repo } from '../../api/shapes';
import type { CommitData, Names, Signer } from '../../api/shapes-history';
import { commitAddress, pointAddress, repoAddress, shortId } from '../../app/addresses';
import { useActions } from '../../app/actions';
import { Answered } from '../../app/Answered';
import { Awaited } from '../../app/Awaited';
import { Heading, Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Author } from '../../design/Avatar';
import { CopyButton } from '../../design/CopyButton';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { CodeShape } from '../../design/Shape';
import { Time } from '../../design/Time';
import { useLookingAgain } from '../actions/look-again';
import { named, RefLabel } from '../commits/CommitRow';
import { Diff } from '../diff/Diff';
import { whyEmpty } from '../diff/empty';
import { isChecking } from '../merges/standing';
import { linked } from './links';
import '../commits/history.css';
import './commit.css';

const Checks = lazy(() => import('../merges/Checks'));

/** `/{owner}/{repo}/commit/{id}` */
export default function CommitPage() {
  const page = usePage<CommitData>();
  return (
    <Answered page={page()} waiting={<CodeShape title={t.title} />}>
      {(data) => <Commit data={data()} />}
    </Answered>
  );
}

function Commit(props: { data: CommitData }) {
  const commit = () => props.data.commit;
  const later = usePatience(
    () => props.data,
    ({ diff, branches, tags }) => !diff || !branches || !tags,
  );
  const location = useLocation();
  useLookingAgain(
    () => location.pathname,
    () => (isChecking(props.data.checks) ? 8000 : undefined),
  );
  const files = () => pointAddress(props.data.repo, { kind: 'commit', name: commit().id });
  const plain = (end: string) => `${commitAddress(props.data.repo, commit().id)}${end}`;
  useActions(() => [
    {
      words: commits.browse,
      group: t.titleOf({ id: shortId(commit().id) }),
      icon: 'folder',
      to: files(),
    },
  ]);
  const isSame = () =>
    commit().author.name === commit().committer.name &&
    commit().author.email === commit().committer.email;

  return (
    <Page title={commit().subject || t.titleOf({ id: shortId(commit().id) })} heading="own">
      <article class="sheet commit-sheet">
        <div class="commit-words">
          <div class="commit-top">
            <Heading class="commit-title">
              <span dir="auto">{commit().subject || commits.noMessage}</span>
            </Heading>
            <div class="commit-do">
              <a class="button quiet" href={files()}>
                <Icon name="folder" />
                {t.browse}
              </a>
              <Menu
                class="icon-button"
                button={<Icon name="more" />}
                label={t.more}
                title={t.more}
                align="end"
              >
                {/* The server answers these as text, so the browser has to go there itself. */}
                <a href={plain('.diff')} rel="external">
                  {t.asDiff}
                </a>
                <a href={plain('.patch')} rel="external">
                  {t.asPatch}
                </a>
              </Menu>
            </div>
          </div>
          <Show when={commit().body}>
            <p class="commit-body" dir="auto">
              <For each={linked(commit().body)}>
                {(part) =>
                  part.href ? (
                    <a href={part.href} rel="nofollow noopener noreferrer external">
                      {part.text}
                    </a>
                  ) : (
                    part.text
                  )
                }
              </For>
            </p>
          </Show>
          <Show when={commit().cut}>
            <p class="muted">
              {t.cut({
                patch: (words) => (
                  <a href={plain('.patch')} rel="external">
                    {words}
                  </a>
                ),
              })}
            </p>
          </Show>
          <Show when={commit().trailers.length > 0}>
            <dl class="trailers">
              <For each={commit().trailers}>
                {(trailer) => (
                  <div>
                    <dt>{trailer.key}</dt>
                    <dd>
                      <Show when={trailer.person} fallback={<bdi>{trailer.value}</bdi>}>
                        {(person) => <Person of={person()} />}
                      </Show>
                    </dd>
                  </div>
                )}
              </For>
            </dl>
          </Show>
        </div>
        <dl class="commit-facts">
          <div>
            <dt>{isSame() ? t.author : t.writtenBy}</dt>
            <dd>
              <Person of={commit().author} /> <Time at={commit().authored_at} />
            </dd>
          </div>
          <Show when={!isSame()}>
            <div>
              <dt>{t.committedBy}</dt>
              <dd>
                <Person of={commit().committer} /> <Time at={commit().committed_at} />
              </dd>
            </div>
          </Show>
          <div>
            <dt>{t.id}</dt>
            <dd>
              <code class="whole-id">{commit().id}</code>
              <CopyButton text={commit().id} label={t.copyId} />
            </dd>
          </div>
          <div>
            <dt>{commit().parents.length > 1 ? t.parents : t.parent}</dt>
            <dd class="parents">
              <For each={commit().parents} fallback={<span class="muted">{t.noParent}</span>}>
                {(parent) => (
                  <a href={commitAddress(props.data.repo, parent.id)}>
                    <code>{shortId(parent.id)}</code> <span dir="auto">{parent.subject}</span>
                  </a>
                )}
              </For>
            </dd>
          </div>
          <Show when={props.data.checks.state}>
            <div>
              <dt>{t.checks}</dt>
              <dd>
                <Loading fallback={null}>
                  <Checks of={props.data.checks} />
                </Loading>
              </dd>
            </div>
          </Show>
          <Holders repo={props.data.repo} kind="branch" of={props.data.branches} later={later} />
          <Holders repo={props.data.repo} kind="tag" of={props.data.tags} later={later} />
          <Show when={commit().signature}>
            {(kind) => (
              <div>
                <dt>{t.signature}</dt>
                <dd>
                  {kind() === 'unknown' ? t.unknownSignature : kind()}{' '}
                  <span class="muted">{commits.notChecked}</span>
                </dd>
              </div>
            )}
          </Show>
        </dl>
      </article>
      <Show
        when={props.data.diff}
        fallback={
          <p class="muted" role="status">
            <Awaited later={later}>{changes.finding}</Awaited>
          </p>
        }
      >
        {(diff) => (
          <>
            <Show when={commit().parents.length > 1}>
              <p class="muted">
                {t.firstParent({
                  parent: () => (
                    <a href={commitAddress(props.data.repo, commit().parents[0]?.id ?? '')}>
                      <code>{shortId(commit().parents[0]?.id ?? '')}</code>
                    </a>
                  ),
                })}
              </p>
            </Show>
            <Show
              when={diff().total > 0}
              fallback={<p class="lead">{whyEmpty(diff(), emptyInWords(props.data))}</p>}
            >
              <Diff repo={props.data.repo} diff={diff()} ignoresSpace={props.data.ignores_space} />
            </Show>
          </>
        )}
      </Show>
    </Page>
  );
}

const emptyInWords = ({ commit, ignores_space }: CommitData) => {
  if (ignores_space) return changes.onlyBlanks;
  return commit.parents.length > 1 ? t.emptyMerge : t.empty;
};

/** Somebody as Git has them, with the address that they gave. */
function Person(props: { of: Signer }) {
  return (
    <span class="person">
      <Author of={named(props.of)} />
      <Show when={props.of.email}>
        <bdi class="muted small email">{props.of.email}</bdi>
      </Show>
    </span>
  );
}

const SHOWN = 6;

function Holders(props: { repo: Repo; kind: 'branch' | 'tag'; of: Names | null; later: Later }) {
  const names = createMemo(() => props.of?.names ?? []);
  return (
    <Show when={props.of === null || names().length > 0}>
      <div>
        <dt>{props.kind === 'branch' ? t.branchesWithIt : t.tagsWithIt}</dt>
        <dd class="holders">
          <Show
            when={props.of}
            fallback={
              <span class="muted">
                <Awaited later={props.later}>{t.looking}</Awaited>
              </span>
            }
          >
            <For each={names().slice(0, SHOWN)}>
              {(name) => <RefLabel repo={props.repo} of={{ kind: props.kind, name }} />}
            </For>
            <Show when={names().length > SHOWN || props.of?.more}>
              <Menu
                class="as-link"
                button={
                  props.of?.more
                    ? t.moreThan({ count: names().length })
                    : t.moreNames({ count: names().length - SHOWN })
                }
              >
                <For each={names()}>
                  {(name) => (
                    <a href={pointAddress(props.repo, { kind: props.kind, name }, '', 'commits')}>
                      <Icon name={props.kind} />
                      <bdi>{name}</bdi>
                    </a>
                  )}
                </For>
                <Show when={props.of?.more}>
                  <a
                    href={`${repoAddress(props.repo)}/${props.kind === 'branch' ? 'branches' : 'tags'}`}
                  >
                    {props.kind === 'branch' ? t.allBranches : t.allTags}
                  </a>
                </Show>
              </Menu>
            </Show>
          </Show>
        </dd>
      </div>
    </Show>
  );
}
