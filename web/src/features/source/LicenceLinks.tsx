import { For, Show } from 'solid-js';
import type { Point, Repo } from '../../api/shapes';
import type { LicenceNames } from '../../api/shapes-source';
import { encodePath, repoAddress } from '../../app/addresses';
import { Icon } from '../../design/Icon';

/**
 * Under which licence one may use this. All that are known are named, and lead to what they mean.
 * Words that are nobody's standard lead to their file. That there is none is only said to those
 * who can change it.
 */
export function LicenceLinks(props: { repo: Repo; point: Point; licences: LicenceNames }) {
  const mayWrite = () => props.repo.permission !== 'read';
  const custom = () => props.licences.custom;
  const known = () => props.licences.known;
  return (
    <div class="licences">
      <Show when={known().length > 0}>
        <a class="licence" href={`${repoAddress(props.repo)}/licence`}>
          <Icon name="licence" />
          <span>
            <span class="sr">{known().length > 1 ? 'Licences: ' : 'Licence: '}</span>
            {known().join(', ')}
          </span>
        </a>
      </Show>
      <For each={custom().slice(0, 3)}>
        {(file) => (
          <a
            class="licence"
            title={file.path}
            href={`${repoAddress(props.repo)}/src/${props.point.kind}/${encodePath(props.point.name)}/${file.link}`}
          >
            <Icon name="licence" />
            <span>
              Custom licence
              <Show when={custom().length > 1}>
                <span class="sr"> in {file.path}</span>
              </Show>
            </span>
          </a>
        )}
      </For>
      <Show when={custom().length > 3}>
        <a href={`${repoAddress(props.repo)}/licence`}>All licences</a>
      </Show>
      <Show when={known().length + custom().length === 0 && mayWrite()}>
        <span class="licence none">
          <Icon name="licence" />
          <span>
            No licence <span class="muted">(only those who can push see this)</span>
          </span>
        </span>
      </Show>
    </div>
  );
}
