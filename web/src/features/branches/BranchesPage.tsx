import * as t from '#texts/branches';
import * as commits from '#texts/commits';
import { createSignal, For, Show } from 'solid-js';
import { inWords } from '../../api/client';
import { usePatience } from '../../api/patient';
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
    <Answered page={page()} waiting={<RowsShape title={t.title} />}>
      {(data) => <Branches data={data()} />}
    </Answered>
  );
}

type Open = { what: 'new' } | { what: 'rename' | 'delete'; name: string };
/** After so long without a commit a branch is drawn pale. */
const STALE_MS = 90 * 24 * 60 * 60 * 1000;

function Branches(props: { data: BranchesData }) {
  const repo = () => props.data.repo;
  usePatience(
    () => props.data,
    ({ items, repo }) => items.some(({ name, apart }) => !apart && name !== repo.default_branch),
  );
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
            words: t.create,
            group: `${repo().owner}/${repo().name}`,
            icon: 'plus',
            keys: 'n',
            run: () => setOpen({ what: 'new' }),
          },
        ]
      : [],
  );
  return (
    <Page title={t.title} heading="hidden">
      <div class="list-tools">
        <SearchField label={t.find} q={props.data.q} />
        <Show when={mayChange(repo())}>
          <button class="button" type="button" onClick={() => setOpen({ what: 'new' })}>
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
        label={t.pages}
      />
      <Show
        when={
          props.data.deleted.length > 0 || props.data.deleted_more || props.data.deleted_number > 1
        }
      >
        <Deleted repo={repo()} branches={props.data.deleted} />
        <Pages
          page={props.data.deleted_number}
          more={props.data.deleted_more}
          label={t.deletedPages}
          name="deleted"
          anchor="deleted-branches"
        />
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
  const copy = async () => toast((await copyText(props.branch.name)) ? t.copied : t.notCopied);
  return (
    <li class={{ stale: isStale() }}>
      <div class="ref-main">
        <div class="ref-title">
          <Icon name="branch" />
          <a class="ref-link" href={pointAddress(props.repo, point())}>
            <bdi>{props.branch.name}</bdi>
          </a>
          <Show when={isDefault()}>
            <span class="label">{t.isDefault}</span>
          </Show>
          <Show when={isStale()}>
            <span class="muted small">{t.stale}</span>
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
            {props.branch.commit.subject || commits.noMessage}
          </a>
        </div>
      </div>
      <Show when={!isDefault() && props.branch.apart} fallback={<span class="apart" />}>
        {(apart) => <Apart repo={props.repo} name={props.branch.name} of={apart()} />}
      </Show>
      <Menu
        class="icon-button"
        button={<Icon name="more" />}
        label={t.more({ branch: props.branch.name })}
        align="end"
      >
        {(close) => (
          <>
            <a href={pointAddress(props.repo, point(), '', 'commits')}>
              <Icon name="commit" />
              {commits.title}
            </a>
            <button
              type="button"
              onClick={() => {
                close();
                void copy();
              }}
            >
              <Icon name="copy" />
              {t.copyName}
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
                {t.rename}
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
                  {t.deleteIt}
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
      setWrong(t.notBroughtBack({ branch: branch.name, reason: inWords(error) }));
    }
    setBusy('');
  };
  return (
    <section class="deleted" aria-labelledby="deleted-branches">
      <h2 class="title" id="deleted-branches">
        {t.deleted}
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
                    {t.wasAt({
                      commit: () => (
                        <a href={commitAddress(props.repo, branch.commit.id)}>
                          <code>{shortId(branch.commit.id)}</code>
                        </a>
                      ),
                    })}
                  </span>
                  <span>{t.deletedAt({ time: () => <Time at={branch.deleted_at} /> })}</span>
                </div>
              </div>
              <button
                class="button quiet"
                type="button"
                aria-busy={busy() === branch.name ? 'true' : 'false'}
                aria-label={t.bringBackName({ branch: branch.name })}
                onClick={() => bring(branch)}
              >
                {t.bringBack}
              </button>
            </li>
          )}
        </For>
      </ul>
    </section>
  );
}
