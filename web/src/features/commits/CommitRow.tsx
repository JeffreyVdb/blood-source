import { For, Show } from 'solid-js';
import type { Repo, Someone } from '../../api/shapes';
import type { CommitRow as Row, RefName } from '../../api/shapes-history';
import { commitAddress, encodePath, pointAddress, repoAddress, shortId } from '../../app/addresses';
import { Author } from '../../design/Avatar';
import { CopyButton } from '../../design/CopyButton';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';

/** Git lets people leave their name out. */
export const named = <T extends Someone>(who: T): T =>
  who.name ? who : { ...who, name: 'No name' };

/** So many names of branches and tags stand in a row. A number stands for the others. */
const NAMES = 2;

/** One commit to a row, always of the same height. */
export function CommitRow(props: { repo: Repo; row: Row; path?: string }) {
  const to = () => commitAddress(props.repo, props.row.id);
  // The files as they were then: all of them, or the one that this history is about.
  const files = () => {
    const path =
      props.row.link ??
      (props.row.path || props.path ? encodePath(props.row.path ?? props.path ?? '') : '');
    return `${repoAddress(props.repo)}/src/commit/${props.row.id}${path && `/${path}`}`;
  };
  return (
    <div class="commit-row" role="listitem">
      <div class="commit-main">
        <a class={['commit-subject', { muted: !props.row.subject }]} href={to()} dir="auto">
          {props.row.subject || 'No message'}
        </a>
        <Show when={props.row.refs}>{(refs) => <RefNames repo={props.repo} refs={refs()} />}</Show>
        <Show when={props.row.path && props.row.path !== props.path}>
          <span class="commit-path muted" title={props.row.path}>
            as {props.row.path}
          </span>
        </Show>
      </div>
      <div class="commit-who">
        <Author of={named(props.row.author)} />
        <Time at={props.row.committed_at} />
      </div>
      <div class="commit-tools">
        <a class="commit-id" href={to()} tabindex="-1" aria-hidden="true">
          <code>{shortId(props.row.id)}</code>
        </a>
        <CopyButton text={props.row.id} label={`Copy the id ${shortId(props.row.id)}`} />
        <a
          class="icon-button"
          href={files()}
          title="Browse the files at this commit"
          aria-label={`Browse the files at ${shortId(props.row.id)}`}
        >
          <Icon name="folder" />
        </a>
      </div>
    </div>
  );
}

function RefNames(props: { repo: Repo; refs: RefName[] }) {
  const others = () => props.refs.slice(NAMES);
  return (
    <span class="ref-names">
      <For each={props.refs.slice(0, NAMES)}>
        {(ref) => <RefLabel repo={props.repo} of={ref} />}
      </For>
      <Show when={others().length > 0}>
        <span
          class="label"
          title={others()
            .map((ref) => ref.name)
            .join('\n')}
        >
          +{others().length}
          <span class="sr"> more branches or tags</span>
        </span>
      </Show>
    </span>
  );
}

/** The name of a branch or tag at a commit. It leads to the history from there. */
export function RefLabel(props: { repo: Repo; of: RefName }) {
  return (
    <a
      class={['ref-label', props.of.kind]}
      href={pointAddress(props.repo, props.of, '', 'commits')}
      title={`${props.of.kind === 'tag' ? 'Tag' : 'Branch'} ${props.of.name}`}
    >
      <Icon name={props.of.kind} />
      <span class="sr">{props.of.kind === 'tag' ? 'Tag' : 'Branch'} </span>
      <bdi>{props.of.name}</bdi>
    </a>
  );
}
