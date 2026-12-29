import * as repository from '#texts/repository';
import * as t from '#texts/source';
import { For, Show } from 'solid-js';
import type { Point, Repo } from '../../api/shapes';
import type { LicenceNames } from '../../api/shapes-source';
import { encodePath, repoAddress } from '../../app/addresses';
import { list } from '../../app/language';
import { Icon } from '../../design/Icon';
import { isPhone } from '../../design/media';

/**
 * Under which licence one may use this. All that are known are named, and lead to what they mean.
 * Words that are nobody's standard lead to their file.
 */
export function LicenceLinks(props: { repo: Repo; point: Point; licences: LicenceNames }) {
  const custom = () => props.licences.custom;
  const known = () => props.licences.known;
  const grouped = () => isPhone() && known().length + custom().length > 1;
  return (
    <div class="licences">
      <Show
        when={!grouped()}
        fallback={
          <a class="licence" href={`${repoAddress(props.repo)}/licence`}>
            <Icon name="licence" />
            <span>{t.allLicences}</span>
          </a>
        }
      >
        <Show when={known().length > 0}>
          <a
            class="licence"
            href={`${repoAddress(props.repo)}/licence`}
            aria-label={(known().length > 1 ? t.licences : t.licence)({ names: list(known()) })}
          >
            <Icon name="licence" />
            <span>{list(known())}</span>
          </a>
        </Show>
        <For each={custom().slice(0, 3)}>
          {(file) => (
            <a
              class="licence"
              title={file.path}
              aria-label={custom().length > 1 ? t.customLicenceIn({ path: file.path }) : undefined}
              href={`${repoAddress(props.repo)}/src/${props.point.kind}/${encodePath(props.point.name)}/${file.link}`}
            >
              <Icon name="licence" />
              <span>{repository.customLicence}</span>
            </a>
          )}
        </For>
        <Show when={custom().length > 3}>
          <a href={`${repoAddress(props.repo)}/licence`}>{t.allLicences}</a>
        </Show>
        <Show when={known().length + custom().length === 0}>
          <span class="licence none">
            <Icon name="licence" />
            {t.noLicence}
          </span>
        </Show>
      </Show>
    </div>
  );
}
