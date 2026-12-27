import { createMemo, For, Show } from 'solid-js';
import { usePatience } from '../../api/patient';
import type { Repo } from '../../api/shapes';
import type { CommitData, Names, Signer } from '../../api/shapes-history';
import { commitAddress, pointAddress, repoAddress, shortId } from '../../app/addresses';
import { useActions } from '../../app/actions';
import { Answered } from '../../app/Answered';
import { Heading, Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Author } from '../../design/Avatar';
import { CopyButton } from '../../design/CopyButton';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { CodeShape } from '../../design/Shape';
import { Time } from '../../design/Time';
import { named, RefLabel } from '../commits/CommitRow';
import { Diff } from '../diff/Diff';
import { linked } from './links';
import '../commits/history.css';
import './commit.css';

/** `/{owner}/{repo}/commit/{id}` */
export default function CommitPage() {
  const page = usePage<CommitData>();
  return (
    <Answered page={page()} waiting={<CodeShape title="Commit" />}>
      {(data) => <Commit data={data()} />}
    </Answered>
  );
}

function Commit(props: { data: CommitData }) {
  const commit = () => props.data.commit;
  usePatience(
    () => props.data.diff === null || props.data.branches === null || props.data.tags === null,
  );
  const files = () => pointAddress(props.data.repo, { kind: 'commit', name: commit().id });
  const plain = (end: string) => `${commitAddress(props.data.repo, commit().id)}${end}`;
  useActions(() => [
    {
      words: 'Browse the files at this commit',
      group: `Commit ${shortId(commit().id)}`,
      icon: 'folder',
      to: files(),
    },
  ]);
  const isSame = () =>
    commit().author.name === commit().committer.name &&
    commit().author.email === commit().committer.email;

  return (
    <Page title={commit().subject || `Commit ${shortId(commit().id)}`} heading="own">
      <article class="sheet commit-sheet">
        <div class="commit-words">
          <div class="commit-top">
            <Heading class="commit-title">
              <span dir="auto">{commit().subject || 'No message'}</span>
            </Heading>
            <div class="commit-do">
              <a class="button quiet" href={files()}>
                <Icon name="folder" />
                Browse files
              </a>
              <Menu
                class="icon-button"
                button={<Icon name="more" />}
                label="More about this commit"
                title="More about this commit"
                align="end"
              >
                {/* The server answers these as text, so the browser has to go there itself. */}
                <a href={plain('.diff')} rel="external">
                  As a diff
                </a>
                <a href={plain('.patch')} rel="external">
                  As a patch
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
              The message is longer. All of it is in{' '}
              <a href={plain('.patch')} rel="external">
                the patch
              </a>
              .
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
            <dt>{isSame() ? 'Author' : 'Written by'}</dt>
            <dd>
              <Person of={commit().author} /> <Time at={commit().authored_at} />
            </dd>
          </div>
          <Show when={!isSame()}>
            <div>
              <dt>Committed by</dt>
              <dd>
                <Person of={commit().committer} /> <Time at={commit().committed_at} />
              </dd>
            </div>
          </Show>
          <div>
            <dt>Commit</dt>
            <dd>
              <code class="whole-id">{commit().id}</code>
              <CopyButton text={commit().id} label="Copy the id" />
            </dd>
          </div>
          <div>
            <dt>{commit().parents.length > 1 ? 'Parents' : 'Parent'}</dt>
            <dd class="parents">
              <For
                each={commit().parents}
                fallback={<span class="muted">None: a history begins here</span>}
              >
                {(parent) => (
                  <a href={commitAddress(props.data.repo, parent.id)}>
                    <code>{shortId(parent.id)}</code> <span dir="auto">{parent.subject}</span>
                  </a>
                )}
              </For>
            </dd>
          </div>
          <Holders repo={props.data.repo} kind="branch" of={props.data.branches} />
          <Holders repo={props.data.repo} kind="tag" of={props.data.tags} />
          <Show when={commit().signature}>
            {(kind) => (
              <div>
                <dt>Signature</dt>
                <dd>
                  {kind() === 'unknown' ? 'Of an unknown kind' : kind()}{' '}
                  <span class="muted">Blood Source has not checked it.</span>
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
            Finding what changed takes a while. It appears here when it is done.
          </p>
        }
      >
        {(diff) => (
          <>
            <Show when={commit().parents.length > 1}>
              <p class="muted">
                Compared with the first parent,{' '}
                <a href={commitAddress(props.data.repo, commit().parents[0]?.id ?? '')}>
                  <code>{shortId(commit().parents[0]?.id ?? '')}</code>
                </a>
                : this is what the merge brought.
              </p>
            </Show>
            <Show when={diff().total > 0} fallback={<p class="lead">{emptyInWords(props.data)}</p>}>
              <Diff repo={props.data.repo} diff={diff()} ignoresSpace={props.data.ignores_space} />
            </Show>
          </>
        )}
      </Show>
    </Page>
  );
}

const emptyInWords = ({ commit, ignores_space }: CommitData) => {
  if (ignores_space) return 'Only blanks changed.';
  return commit.parents.length > 1
    ? 'The merge brought no change to the files.'
    : 'This commit changes no files.';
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

function Holders(props: { repo: Repo; kind: 'branch' | 'tag'; of: Names | null }) {
  const names = createMemo(() => props.of?.names ?? []);
  const words = () => (props.kind === 'branch' ? 'Branches' : 'Tags');
  return (
    <Show when={props.of === null || names().length > 0}>
      <div>
        <dt>{words()} with it</dt>
        <dd class="holders">
          <Show when={props.of} fallback={<span class="muted">Looking for them</span>}>
            <For each={names().slice(0, SHOWN)}>
              {(name) => <RefLabel repo={props.repo} of={{ kind: props.kind, name }} />}
            </For>
            <Show when={names().length > SHOWN || props.of?.more}>
              <Menu
                class="as-link"
                button={
                  props.of?.more ? `More than ${names().length}` : `${names().length - SHOWN} more`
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
                  <a href={`${repoAddress(props.repo)}/${words().toLowerCase()}`}>
                    All {words().toLowerCase()}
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
