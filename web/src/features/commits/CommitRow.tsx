import * as t from '#texts/commits';
import { For, Show } from 'solid-js';
import type { Repo, Someone } from '../../api/shapes';
import type { CommitRow as Row, RefName, Signed } from '../../api/shapes-history';
import { commitAddress, encodePath, pointAddress, repoAddress, shortId } from '../../app/addresses';
import { Author } from '../../design/Avatar';
import { CopyButton } from '../../design/CopyButton';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { number } from '../../app/language';

/** Git lets people leave their name out. */
export const named = <T extends Someone>(who: T): T =>
  who.name ? who : { ...who, name: t.noName };

/** Always with the name: a commit can say that somebody else wrote it. */
const signedBy = (of: Signed) => (of.account ? t.signedBy({ name: of.account }) : t.signedByServer);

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
          {props.row.subject || t.noMessage}
        </a>
        <Show when={props.row.refs}>{(refs) => <RefNames repo={props.repo} refs={refs()} />}</Show>
        <Show when={props.row.path && props.row.path !== props.path}>
          <span class="commit-path muted" title={props.row.path}>
            {t.asPath({ path: props.row.path ?? '' })}
          </span>
        </Show>
      </div>
      <div class="commit-who">
        <span class="commit-author">
          <Author of={named(props.row.author)} />
          <Show when={props.row.signed}>
            {(signed) => (
              <span class="commit-signed" title={signedBy(signed())}>
                <Icon name="key" />
                <span class="sr">{signedBy(signed())}</span>
              </span>
            )}
          </Show>
        </span>
        <Time at={props.row.committed_at} />
      </div>
      <div class="commit-tools">
        <a class="commit-id" href={to()} tabindex="-1" aria-hidden="true">
          <code>{shortId(props.row.id)}</code>
        </a>
        <CopyButton text={props.row.id} label={t.copyId({ id: shortId(props.row.id) })} />
        <a
          class="icon-button"
          href={files()}
          title={t.browse}
          aria-label={t.browseAt({ id: shortId(props.row.id) })}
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
          <span aria-hidden="true" dir="ltr">
            +{number(others().length)}
          </span>
          <span class="sr">{t.moreRefs({ count: others().length })}</span>
        </span>
      </Show>
    </span>
  );
}

/** The name of a branch or tag at a commit. It leads to the history from there. */
export function RefLabel(props: { repo: Repo; of: RefName }) {
  const words = () =>
    props.of.kind === 'tag' ? t.tag({ name: props.of.name }) : t.branch({ name: props.of.name });
  return (
    <a
      class={['ref-label', props.of.kind]}
      href={pointAddress(props.repo, props.of, '', 'commits')}
      title={words()}
      aria-label={words()}
    >
      <Icon name={props.of.kind} />
      <bdi>{props.of.name}</bdi>
    </a>
  );
}
