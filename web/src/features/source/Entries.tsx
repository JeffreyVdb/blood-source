import { useLocation } from '@solidjs/router';
import { For, Show } from 'solid-js';
import { pageAddress } from '../../api/page';
import type { CommitLine, Entry, Tree } from '../../api/shapes';
import { commitAddress, encodePath, repoAddress, shortId } from '../../app/addresses';
import { Author } from '../../design/Avatar';
import { FileIcon } from '../../design/Icon';
import { Time } from '../../design/Time';

/** The files and directories of a directory, each with the commit that changed it last. */
export function Entries(props: { tree: Tree; path: string }) {
  const location = useLocation();
  // Below the address of this page and not made from the path: a name can be other than UTF-8.
  const base = () => {
    const { repo, point } = props.tree;
    return props.path
      ? pageAddress(location.pathname)
      : `${repoAddress(repo)}/src/${point.kind}/${encodePath(point.name)}`;
  };
  const above = () => base().slice(0, base().lastIndexOf('/'));
  const commitOf = (entry: Entry) =>
    entry.last === undefined ? undefined : props.tree.last_commits?.commits[entry.last];

  return (
    <div class="sheet tree">
      <Show when={props.tree.last}>
        {(last) => <LastCommit tree={props.tree} commit={last()} />}
      </Show>
      <table>
        <colgroup>
          <col class="tree-name" />
          <col class="tree-commit" />
          <col class="tree-time" />
        </colgroup>
        <thead class="sr">
          <tr>
            <th scope="col">Name</th>
            <th scope="col">Last commit</th>
            <th scope="col">When</th>
          </tr>
        </thead>
        <tbody>
          <Show when={props.path}>
            <tr>
              <td class="tree-name">
                <a href={above()}>
                  <span class="file-icon dir" aria-hidden="true">
                    ..
                  </span>
                  <span class="sr">The directory above</span>
                </a>
              </td>
              <td class="tree-commit" />
              <td class="tree-time" />
            </tr>
          </Show>
          <For each={props.tree.entries}>
            {(entry) => (
              <tr>
                <td class="tree-name">
                  <FileIcon kind={entry.kind} />
                  <Show when={entry.kind !== 'submodule'} fallback={<Submodule entry={entry} />}>
                    <a href={`${base()}/${entry.link ?? encodeURIComponent(entry.name)}`}>
                      {entry.name}
                    </a>
                  </Show>
                </td>
                <td class="tree-commit">
                  <Show when={commitOf(entry)}>
                    {(commit) => (
                      <a href={commitAddress(props.tree.repo, commit().id)}>{commit().subject}</a>
                    )}
                  </Show>
                </td>
                <td class="tree-time">
                  <Show when={commitOf(entry)}>
                    {(commit) => <Time at={commit().committed_at} />}
                  </Show>
                </td>
              </tr>
            )}
          </For>
        </tbody>
      </table>
      <Show when={props.tree.total > props.tree.entries.length}>
        <p class="tree-cut">
          These are the first {props.tree.entries.length.toLocaleString('en-GB')} of{' '}
          {props.tree.total.toLocaleString('en-GB')} entries. Press <kbd>T</kbd> to find any other
          by its name.
        </p>
      </Show>
    </div>
  );
}

function Submodule(props: { entry: Entry }) {
  return (
    <span>
      {props.entry.name} <code class="muted">@ {shortId(props.entry.id)}</code>
    </span>
  );
}

function LastCommit(props: { tree: Tree; commit: CommitLine }) {
  return (
    <header class="last-commit">
      <Author of={props.commit.author} />
      <a class="last-subject" href={commitAddress(props.tree.repo, props.commit.id)}>
        {props.commit.subject}
      </a>
      <span class="last-when">
        <a class="last-id" href={commitAddress(props.tree.repo, props.commit.id)}>
          <span class="sr">Commit </span>
          <code>{shortId(props.commit.id)}</code>
        </a>
        <Time at={props.commit.committed_at} />
      </span>
    </header>
  );
}
