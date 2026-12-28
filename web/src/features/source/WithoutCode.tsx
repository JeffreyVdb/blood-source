import { For, Show } from 'solid-js';
import * as repository from '#texts/repository';
import * as t from '#texts/source';
import type { Repo } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';
import { Icon } from '../../design/Icon';
import { NotOffered } from '../settings/parts';

/** The first page of a repository for somebody whose teams give rights to other parts, but not to the code. */
export default function WithoutCode(props: { repo: Repo }) {
  const parts = () => {
    const { has } = props.repo;
    const at = repoAddress(props.repo);
    return [
      ...(has.issues
        ? [{ icon: 'issue' as const, words: repository.issues, to: `${at}/issues` }]
        : []),
      ...(has.releases && (props.repo.releases > 0 || props.repo.may_write_releases)
        ? [{ icon: 'download' as const, words: repository.releases, to: `${at}/releases` }]
        : []),
      ...(has.wiki
        ? [
            {
              icon: 'wiki' as const,
              words: repository.wiki,
              to: props.repo.wiki_address ?? `${at}/wiki`,
            },
          ]
        : []),
      ...(has.actions
        ? [{ icon: 'play' as const, words: repository.actions, to: `${at}/actions` }]
        : []),
      ...(has.board
        ? [{ icon: 'board' as const, words: repository.board, to: `${at}/board` }]
        : []),
    ];
  };
  return (
    <>
      <Show when={props.repo.description}>
        <p class="prose">{props.repo.description}</p>
      </Show>
      <NotOffered>
        {t.withoutCode}{' '}
        <Show when={props.repo.owner_kind === 'organisation'}>
          {t.withoutCodeAsk({ organisation: props.repo.owner })}
        </Show>
      </NotOffered>
      <Show when={parts().length > 0} fallback={<p class="muted">{t.nothingToShow}</p>}>
        <div class="choices">
          <For each={parts()}>
            {(part) => (
              <a
                class="button quiet"
                href={part.to}
                rel={
                  part.to === props.repo.wiki_address
                    ? 'nofollow noopener noreferrer external'
                    : undefined
                }
              >
                <Icon name={part.icon} />
                {part.words}
              </a>
            )}
          </For>
        </div>
      </Show>
    </>
  );
}
