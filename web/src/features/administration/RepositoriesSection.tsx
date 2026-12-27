import { For, Show } from 'solid-js';
import * as t from '#texts/administration';
import * as list from '#texts/list';
import * as settings from '#texts/settings';
import type { RepositoriesData } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { DeletedRepositories } from '../settings/DeletedRepositories';
import { measuredInWords } from '../settings/words';
import { More, Search, States } from './parts';

const STATES = [
  { state: '', words: t.allRepositories },
  { state: 'deleted', words: t.deletedRepositories },
];

function countInWords({ total: count, q: words, deleted }: RepositoriesData): string {
  if (deleted) return words ? t.countDeletedWith({ count, words }) : t.countDeleted({ count });
  return words ? t.countRepositoriesWith({ count, words }) : t.countRepositories({ count });
}

export default function RepositoriesSection(props: { data: RepositoriesData }) {
  return (
    <>
      <div class="list-head">
        <Search label={t.searchRepositories} text={props.data.q} />
      </div>
      <States
        label={t.whichRepositories}
        current={props.data.deleted ? 'deleted' : ''}
        states={STATES}
      />
      <p class="muted" role="status">
        {countInWords(props.data)}
      </p>
      <Show
        when={!props.data.deleted}
        fallback={
          <DeletedRepositories
            repositories={props.data.repositories}
            none={props.data.q ? t.noRepositoryFits : t.nothingDeleted}
          />
        }
      >
        <Show
          when={props.data.repositories.length > 0}
          fallback={<p>{props.data.q ? t.noRepositoryFits : t.noRepositories}</p>}
        >
          <ul class="sheet rows things">
            <For each={props.data.repositories} keyed={(repository) => repository.id}>
              {(repository) => (
                <li>
                  <Icon name={repository().private ? 'lock' : 'repo'} />
                  <div class="thing">
                    <span class="thing-name">
                      <a href={repoAddress(repository())}>
                        {repository().owner}/{repository().name}
                      </a>
                      <Show when={repository().private}>
                        <span class="label">{list.isPrivate}</span>
                      </Show>
                      <Show when={repository().archived}>
                        <span class="label">{list.archived}</span>
                      </Show>
                    </span>
                    <span class="muted">
                      <Show when={repository().pushed_at} fallback={t.nothingPushed}>
                        {(at) => t.lastPush({ time: () => <Time at={at()} /> })}
                      </Show>
                    </span>
                  </div>
                  <span class="num">
                    {repository().pushed_at ? measuredInWords(repository().size) : settings.empty}
                  </span>
                  <a href={`${repoAddress(repository())}/settings`}>
                    {t.settingsOf({
                      repository: `${repository().owner}/${repository().name}`,
                      more: (words) => <span class="sr">{words}</span>,
                    })}
                  </a>
                </li>
              )}
            </For>
          </ul>
        </Show>
      </Show>
      <More data={props.data} />
    </>
  );
}
