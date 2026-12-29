import * as t from '#texts/source';
import type { CommitLine, Repo } from '../../api/shapes';
import { commitAddress, shortId } from '../../app/addresses';
import { Author } from '../../design/Avatar';
import { Time } from '../../design/Time';

/** The commit that changed something last, above the files. */
export function LastCommitLine(props: { repo: Repo; commit: CommitLine; vessel?: boolean }) {
  const address = () => commitAddress(props.repo, props.commit.id);
  return (
    <header class={['last-commit', { 'on-clot': props.vessel }]}>
      <Author of={props.commit.author} />
      <a class="last-subject" href={address()}>
        {props.commit.subject}
      </a>
      <a class="last-when" href={address()}>
        <span class="sr">{t.commit({ id: shortId(props.commit.id) })} </span>
        <code class="last-id" aria-hidden="true">
          {shortId(props.commit.id)}
        </code>
        <Time at={props.commit.committed_at} />
      </a>
    </header>
  );
}
