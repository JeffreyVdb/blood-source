import * as t from '#texts/repository-empty';
import { createEffect, For, lazy, Show } from 'solid-js';
import { forget } from '../../api/page';
import type { Repo } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';
import { CopyButton } from '../../design/CopyButton';
import { Empty } from '../../design/Empty';
import { cloneAddress, CloneAddress } from '../repository/ClonePanel';

const Filling = lazy(() => import('./Filling'));

/** A repository without a commit at its default branch: how to bring the first one. */
export default function EmptyRepository(props: { repo: Repo }) {
  const mayPush = () => props.repo.permission !== 'read' && !props.repo.archived;
  useFirstPush(() => props.repo);
  return (
    <Show when={props.repo.empty} fallback={<NoDefault repo={props.repo} />}>
      <Show when={!props.repo.mirror} fallback={<Filling repo={props.repo} />}>
        <Empty title={t.title}>
          <p>{mayPush() ? t.pushFirst : t.nothingYet}</p>
        </Empty>
        <Show when={mayPush()}>
          <Commands repo={props.repo} />
        </Show>
      </Show>
    </Show>
  );
}

/** How often the page looks for the first push: often at first, then less and less. */
const FIRST_MS = 2000;
const MOST_MS = 30_000;

/**
 * Asks again until something was pushed, while somebody looks. The answer to 'still nothing' has
 * no body, and coming back to the window asks at once.
 */
function useFirstPush(repo: () => Repo) {
  createEffect(
    () => (repo().empty ? repoAddress(repo()) : undefined),
    (address) => {
      if (!address) return;
      let wait = FIRST_MS;
      let timer: ReturnType<typeof setTimeout>;
      const later = () => (timer = setTimeout(look, wait));
      const look = async () => {
        if (document.visibilityState === 'visible') await forget(address);
        wait = Math.min(MOST_MS, wait * 1.15);
        clearTimeout(timer);
        if (!isOver) later();
      };
      const soon = () => {
        if (document.visibilityState !== 'visible') return;
        wait = FIRST_MS;
        clearTimeout(timer);
        void look();
      };
      let isOver = false;
      later();
      document.addEventListener('visibilitychange', soon);
      return () => {
        isOver = true;
        clearTimeout(timer);
        document.removeEventListener('visibilitychange', soon);
      };
    },
  );
}

function Commands(props: { repo: Repo }) {
  const branch = () => shellWord(props.repo.default_branch);
  const address = () => cloneAddress(props.repo);
  const format = () => (props.repo.object_format === 'sha256' ? ' --object-format=sha256' : '');
  const isSsh = () => address() === props.repo.clone_ssh;
  const ways = () => [
    {
      title: t.newProject,
      about: t.newProjectAbout,
      commands: t.newProjectCommands,
      copy: t.copyNewProject,
      lines: [
        `git init -b ${branch()}${format()}`,
        'git add .',
        'git commit --allow-empty -m "First commit"',
        `git remote add origin ${address()}`,
        `git push -u origin ${branch()}`,
      ],
    },
    {
      title: t.existing,
      about: t.existingAbout,
      commands: t.existingCommands,
      copy: t.copyExisting,
      lines: [
        `git remote add origin ${address()}`,
        'git push -u origin --all',
        'git push origin --tags',
      ],
    },
  ];
  return (
    <div class="begin">
      <div class="begin-way">
        <CloneAddress repo={props.repo} />
        <p class="hint">
          <Show
            when={isSsh()}
            fallback={t.needsToken({
              link: (words) => <a href="/user/settings/applications">{words}</a>,
            })}
          >
            {t.needsKey({ link: (words) => <a href="/user/settings/keys">{words}</a> })}
          </Show>
        </p>
      </div>
      <For each={ways()} keyed={(way) => way.title}>
        {(way) => (
          <section>
            <h2 class="title">{way().title}</h2>
            <p>{way().about}</p>
            <div class="sheet begin-commands">
              <pre class="code" tabindex="0" aria-label={way().commands}>
                {way().lines.join('\n')}
              </pre>
              <CopyButton text={way().lines.join('\n')} label={way().copy} />
            </div>
          </section>
        )}
      </For>
    </div>
  );
}

/** Branch names may hold characters that a shell takes for its own. */
const shellWord = (word: string) =>
  /^[\w./-]+$/.test(word) ? word : `'${word.replaceAll("'", `'\\''`)}'`;

function NoDefault(props: { repo: Repo }) {
  return (
    <div class="sheet panel">
      <h2 class="title">{t.noDefault}</h2>
      <p>
        {t.noDefaultAbout({
          branch: () => <code class="address">{props.repo.default_branch}</code>,
          link: (words) => <a href={`${repoAddress(props.repo)}/branches`}>{words}</a>,
        })}
      </p>
    </div>
  );
}
