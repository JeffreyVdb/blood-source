import * as t from '#texts/source';
import type { CommitLine, Repo } from '../../api/shapes';
import { commitAddress, shortId } from '../../app/addresses';
import { Author } from '../../design/Avatar';
import { Time } from '../../design/Time';

/** The commit that changed something last, on one line. */
export function LastCommitLine(props: { repo: Repo; commit: CommitLine; vessel?: boolean }) {
  const address = () => commitAddress(props.repo, props.commit.id);
  return (
    <header class={['last-commit', { 'on-clot': props.vessel }]}>
      <Author of={props.commit.author} />
      <a class="last-subject" href={address()}>
        {props.commit.subject}
      </a>
      <span class="last-when">
        <a class="last-id" href={address()} aria-label={t.commit({ id: shortId(props.commit.id) })}>
          <code>{shortId(props.commit.id)}</code>
        </a>
        <Time at={props.commit.committed_at} />
      </span>
    </header>
  );
}
