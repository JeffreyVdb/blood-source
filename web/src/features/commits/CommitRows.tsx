import { For } from 'solid-js';
import type { Repo } from '../../api/shapes';
import type { CommitRow as Row } from '../../api/shapes-history';
import { CommitRow } from './CommitRow';

/** A few commits without a graph, below each other. */
export function CommitRows(props: { repo: Repo; rows: readonly Row[]; path?: string }) {
  return (
    <div class="sheet commit-list" role="list">
      <For each={props.rows}>
        {(row) => <CommitRow repo={props.repo} row={row} path={props.path} />}
      </For>
    </div>
  );
}
