import { Show } from 'solid-js';
import type { Repo } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';
import { Empty } from '../../design/Empty';
import { cloneAddress, CloneAddress } from '../repository/CloneMenu';

/** A repository without a commit at its default branch: how to bring the first one. */
export default function EmptyRepository(props: { repo: Repo }) {
  const mayPush = () => props.repo.permission !== 'read' && !props.repo.archived;
  const branch = () => props.repo.default_branch;
  return (
    <Show when={props.repo.empty} fallback={<NoDefault repo={props.repo} />}>
      <Empty title="No commits yet">
        <p>
          {mayPush()
            ? 'Push the first one from your computer.'
            : 'There is nothing to see until somebody pushes.'}
        </p>
      </Empty>
      <Show when={mayPush()}>
        <div class="begin">
          <CloneAddress repo={props.repo} />
          <section>
            <h2 class="title">Push a repository you have</h2>
            <pre class="code sheet" tabindex="0" aria-label="Commands for a repository you have">
              {`git remote add origin ${cloneAddress(props.repo)}\ngit push -u origin ${branch()}`}
            </pre>
          </section>
          <section>
            <h2 class="title">Or begin a new one</h2>
            <pre class="code sheet" tabindex="0" aria-label="Commands for a new repository">
              {`git init -b ${branch()}${props.repo.object_format === 'sha256' ? ' --object-format=sha256' : ''}\ngit add .\ngit commit -m "Begin"\ngit remote add origin ${cloneAddress(props.repo)}\ngit push -u origin ${branch()}`}
            </pre>
          </section>
        </div>
      </Show>
    </Show>
  );
}

function NoDefault(props: { repo: Repo }) {
  return (
    <div class="sheet panel">
      <h2 class="title">The default branch does not exist</h2>
      <p>
        It is <code class="address">{props.repo.default_branch}</code>, and nobody has pushed it
        yet. <a href={`${repoAddress(props.repo)}/branches`}>See the branches there are</a>
      </p>
    </div>
  );
}
