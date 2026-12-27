import { createSignal, For, Show } from 'solid-js';
import { inWords } from '../../api/client';
import type { Repo } from '../../api/shapes';
import type { BranchesData, BranchLine, DeletedBranch } from '../../api/shapes-history';
import { commitAddress, pointAddress, shortId } from '../../app/addresses';
import { useActions } from '../../app/actions';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { copyText } from '../../design/copy';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { Pages } from '../../design/Pages';
import { RowsShape } from '../../design/Shape';
import { Time } from '../../design/Time';
import { toast } from '../../design/toast';
import { Author } from '../../design/Avatar';
import { named } from '../commits/CommitRow';
import { Apart } from './Apart';
import { bringBack, DeleteRef, mayChange, NewBranch, RenameBranch } from './RefDialogs';
import { SearchField } from './SearchField';
import './refs.css';

/** `/{owner}/{repo}/branches` */
export default function BranchesPage() {
  const page = usePage<BranchesData>();
  return (
    <Answered page={page()} waiting={<RowsShape title="Branches" />}>
      {(data) => <Branches data={data()} />}
    </Answered>
  );
}

type Open = { what: 'new' } | { what: 'rename' | 'delete'; name: string };
/** After so long without a commit a branch is drawn pale. */
const STALE_MS = 90 * 24 * 60 * 60 * 1000;

function Branches(props: { data: BranchesData }) {
  const repo = () => props.data.repo;
  const [open, setOpen] = createSignal<Open>();
  const close = () => setOpen(undefined);
  const nameOf = (what: 'rename' | 'delete') => {
    const now = open();
    return now?.what === what ? now.name : undefined;
  };
  useActions(() =>
    mayChange(repo())
      ? [
          {
            words: 'New branch',
            group: `${repo().owner}/${repo().name}`,
            icon: 'plus',
            keys: 'n',
            run: () => setOpen({ what: 'new' }),
          },
        ]
      : [],
  );
  return (
    <Page title="Branches" heading="hidden">
      <div class="list-tools">
        <SearchField label="Find a branch" q={props.data.q} />
        <Show when={mayChange(repo())}>
          <button class="button" type="button" onClick={() => setOpen({ what: 'new' })}>
            <Icon name="plus" />
            New branch
          </button>
        </Show>
      </div>
      <Show
        when={props.data.items.length > 0}
        fallback={
          <p class="lead prose">
            {props.data.q
              ? `No branch has “${props.data.q}” in its name.`
              : 'There are no branches here.'}
          </p>
        }
      >
        <ul class="sheet ref-list">
          <For each={props.data.items} keyed={(branch) => branch.name}>
            {(branch) => (
              <Row
                repo={repo()}
                branch={branch()}
                onRename={() => setOpen({ what: 'rename', name: branch().name })}
                onDelete={() => setOpen({ what: 'delete', name: branch().name })}
              />
            )}
          </For>
        </ul>
      </Show>
      <Pages
        page={props.data.number}
        more={props.data.number * props.data.size < props.data.total}
        label="Pages of branches"
      />
      <Show when={props.data.deleted.length > 0}>
        <Deleted repo={repo()} branches={props.data.deleted} />
      </Show>
      <Show when={open()?.what === 'new'}>
        <NewBranch repo={repo()} onClose={close} />
      </Show>
      <Show when={nameOf('rename')}>
        {(name) => <RenameBranch repo={repo()} name={name()} onClose={close} />}
      </Show>
      <Show when={nameOf('delete')}>
        {(name) => <DeleteRef repo={repo()} kind="branch" name={name()} onClose={close} />}
      </Show>
    </Page>
  );
}

function Row(props: {
  repo: Repo;
  branch: BranchLine;
  onRename: () => void;
  onDelete: () => void;
}) {
  const point = () => ({ kind: 'branch' as const, name: props.branch.name });
  const isDefault = () => props.branch.name === props.repo.default_branch;
  const isStale = () =>
    !isDefault() && Date.now() - Date.parse(props.branch.commit.committed_at) > STALE_MS;
  const copy = async () =>
    toast(
      (await copyText(props.branch.name))
        ? 'Copied the name'
        : 'The browser did not allow copying the name',
    );
  return (
    <li class={{ stale: isStale() }}>
      <div class="ref-main">
        <div class="ref-title">
          <Icon name="branch" />
          <a class="ref-link" href={pointAddress(props.repo, point())}>
            <bdi>{props.branch.name}</bdi>
          </a>
          <Show when={isDefault()}>
            <span class="label">Default</span>
          </Show>
          <Show when={isStale()}>
            <span class="muted small">Stale</span>
          </Show>
        </div>
        <div class="ref-about">
          <Author of={named(props.branch.commit.author)} />
          <Time at={props.branch.commit.committed_at} />
          <a
            class="ref-subject"
            href={commitAddress(props.repo, props.branch.commit.id)}
            dir="auto"
          >
            {props.branch.commit.subject || 'No message'}
          </a>
        </div>
      </div>
      <Show when={!isDefault() && props.branch.apart} fallback={<span class="apart" />}>
        {(apart) => <Apart repo={props.repo} name={props.branch.name} of={apart()} />}
      </Show>
      <Menu
        class="icon-button"
        button={<Icon name="more" />}
        label={`More about ${props.branch.name}`}
        align="end"
      >
        {(close) => (
          <>
            <a href={pointAddress(props.repo, point(), '', 'commits')}>
              <Icon name="commit" />
              Commits
            </a>
            <button
              type="button"
              onClick={() => {
                close();
                void copy();
              }}
            >
              <Icon name="copy" />
              Copy the name
            </button>
            <Show when={mayChange(props.repo)}>
              <button
                type="button"
                onClick={() => {
                  close();
                  props.onRename();
                }}
              >
                <Icon name="gear" />
                Rename
              </button>
              <Show when={!isDefault()}>
                <button
                  type="button"
                  onClick={() => {
                    close();
                    props.onDelete();
                  }}
                >
                  <Icon name="close" />
                  Delete
                </button>
              </Show>
            </Show>
          </>
        )}
      </Menu>
    </li>
  );
}

function Deleted(props: { repo: Repo; branches: DeletedBranch[] }) {
  const [busy, setBusy] = createSignal('');
  const [wrong, setWrong] = createSignal('');
  const bring = async (branch: DeletedBranch) => {
    if (busy()) return;
    setBusy(branch.name);
    setWrong('');
    try {
      await bringBack(props.repo, branch.name, branch.commit.id);
    } catch (error) {
      setWrong(`${branch.name} could not be brought back. ${inWords(error)}`);
    }
    setBusy('');
  };
  return (
    <section class="deleted" aria-labelledby="deleted-branches">
      <h2 class="title" id="deleted-branches">
        Deleted in the last 30 days
      </h2>
      <div role="alert">{wrong()}</div>
      <ul class="sheet ref-list">
        <For each={props.branches}>
          {(branch) => (
            <li>
              <div class="ref-main">
                <div class="ref-title">
                  <Icon name="branch" />
                  <bdi>{branch.name}</bdi>
                </div>
                <div class="ref-about">
                  <span>
                    was at{' '}
                    <a href={commitAddress(props.repo, branch.commit.id)}>
                      <code>{shortId(branch.commit.id)}</code>
                    </a>
                  </span>
                  <span>
                    deleted <Time at={branch.deleted_at} />
                  </span>
                </div>
              </div>
              <button
                class="button quiet"
                type="button"
                aria-busy={busy() === branch.name ? 'true' : 'false'}
                aria-label={`Bring back ${branch.name}`}
                onClick={() => bring(branch)}
              >
                Bring back
              </button>
            </li>
          )}
        </For>
      </ul>
    </section>
  );
}
