import { For, Show } from 'solid-js';
import type { RepositoriesData } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { DeletedRepositories } from '../settings/DeletedRepositories';
import { counted, measuredInWords } from '../settings/words';
import { More, Search, States } from './parts';

const STATES = [
  { state: '', words: 'All' },
  { state: 'deleted', words: 'Deleted' },
];

export default function RepositoriesSection(props: { data: RepositoriesData }) {
  return (
    <>
      <div class="list-head">
        <Search label="Part of a name, or owner/name" text={props.data.q} />
      </div>
      <States
        label="Which repositories"
        current={props.data.deleted ? 'deleted' : ''}
        states={STATES}
      />
      <p class="muted" role="status">
        {counted(props.data.total, 'repository', 'repositories')}
        {props.data.q && ` with “${props.data.q}” in the name`}
        {props.data.deleted ? ', the last deleted first' : ', the largest first'}
      </p>
      <Show
        when={!props.data.deleted}
        fallback={
          <DeletedRepositories
            repositories={props.data.repositories}
            none={props.data.q ? 'No repository fits.' : 'Nothing was deleted in the last 30 days.'}
          />
        }
      >
        <Show
          when={props.data.repositories.length > 0}
          fallback={
            <p>{props.data.q ? 'No repository fits.' : 'There are no repositories yet.'}</p>
          }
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
                        <span class="label">Private</span>
                      </Show>
                      <Show when={repository().archived}>
                        <span class="label">Archived</span>
                      </Show>
                    </span>
                    <span class="muted">
                      <Show when={repository().pushed_at} fallback="Nothing was pushed yet">
                        {(at) => (
                          <>
                            Last push <Time at={at()} />
                          </>
                        )}
                      </Show>
                    </span>
                  </div>
                  <span class="num">
                    {repository().pushed_at ? measuredInWords(repository().size) : 'Empty'}
                  </span>
                  <a href={`${repoAddress(repository())}/settings`}>
                    Settings
                    <span class="sr">
                      {' '}
                      of {repository().owner}/{repository().name}
                    </span>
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
