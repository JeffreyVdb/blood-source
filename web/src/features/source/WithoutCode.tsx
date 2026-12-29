import { For, Show } from 'solid-js';
import * as repository from '#texts/repository';
import * as t from '#texts/source';
import type { Repo } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';
import { Icon, type IconName } from '../../design/Icon';
import { NotOffered } from '../settings/parts';

const OUTSIDE = 'nofollow noopener noreferrer external';

/**
 * The first page of a repository without its code: it is switched off, or the teams of whoever looks
 * give rights to other parts only. Those who administer it have every right, so for them it is off.
 */
export default function WithoutCode(props: { repo: Repo }) {
  const isOff = () => props.repo.permission === 'admin' || props.repo.permission === 'owner';
  const parts = () => {
    const { has } = props.repo;
    const at = repoAddress(props.repo);
    const wiki = props.repo.wiki_address;
    const all: { is: boolean; icon: IconName; words: string; to: string; isOutside?: boolean }[] = [
      { is: has.issues, icon: 'issue', words: repository.issues, to: `${at}/issues` },
      {
        is: !has.issues && has.tracker !== null,
        icon: 'issue',
        words: repository.issues,
        to: has.tracker ?? '',
        isOutside: true,
      },
      { is: has.board, icon: 'board', words: repository.board, to: `${at}/board` },
      {
        is: has.releases && (props.repo.releases > 0 || props.repo.may_write_releases),
        icon: 'download',
        words: repository.releases,
        to: `${at}/releases`,
      },
      {
        is: has.wiki,
        icon: 'wiki',
        words: repository.wiki,
        to: wiki ?? `${at}/wiki`,
        isOutside: wiki !== undefined,
      },
      { is: has.actions, icon: 'play', words: repository.actions, to: `${at}/actions` },
    ];
    return all.filter((part) => part.is);
  };
  return (
    <>
      <Show when={props.repo.description}>
        <p class="prose">{props.repo.description}</p>
      </Show>
      <NotOffered>
        <Show
          when={isOff()}
          fallback={
            <>
              {t.withoutCode}{' '}
              <Show when={props.repo.owner_kind === 'organisation'}>
                {t.withoutCodeAsk({ organisation: props.repo.owner })}
              </Show>
            </>
          }
        >
          {t.codeIsOff({
            link: (words) => <a href={`${repoAddress(props.repo)}/settings/issues`}>{words}</a>,
          })}
        </Show>
      </NotOffered>
      <Show when={parts().length > 0} fallback={<p class="muted">{t.nothingToShow}</p>}>
        <div class="choices">
          <For each={parts()}>
            {(part) => (
              <a class="button quiet" href={part.to} rel={part.isOutside ? OUTSIDE : undefined}>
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
