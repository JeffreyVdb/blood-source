import { createEffect, createSignal, For, Show } from 'solid-js';
import * as browse from '#texts/browse';
import * as t from '#texts/heat-map';
import { getJson, inWords } from '../../api/client';
import { BASE } from '../../api/page';
import type { DayOfWork } from '../../api/shapes-people';
import { repoAddress } from '../../app/addresses';
import { Icon } from '../../design/Icon';
import { commitsInWords, dayInFull } from './days';

/** Where the commits of one day are, for the repositories that whoever asks may see. */
export function DayRepositories(props: { name: string; date: string; onClose: () => void }) {
  const [answer, setAnswer] = createSignal<{ day?: DayOfWork; error?: string }>({});
  createEffect(
    () => `${BASE}/accounts/${encodeURIComponent(props.name)}/activity?day=${props.date}`,
    (address) => {
      const left = new AbortController();
      getJson(address, { read: (json) => json as DayOfWork, signal: left.signal }).then(
        (day) => setAnswer({ day }),
        (error) => left.signal.aborted || setAnswer({ error: inWords(error) }),
      );
      return () => left.abort();
    },
  );
  return (
    <section class="sheet heat-day" aria-label={dayInFull(props.date)}>
      <header>
        <h3>
          <span role="status">
            {dayInFull(props.date)}
            <Show when={answer().day}>
              {(day) => (
                <>
                  {' '}
                  <span class="muted">{commitsInWords(day().total)}</span>{' '}
                  <span class="muted">
                    {day().more
                      ? t.manyRepositories
                      : t.repositories({ count: day().repositories.length })}
                  </span>
                </>
              )}
            </Show>
          </span>
        </h3>
        <button
          class="icon-button"
          type="button"
          aria-label={t.closeDay}
          onClick={() => props.onClose()}
        >
          <Icon name="close" />
        </button>
      </header>
      <Show when={answer().error}>
        <p class="panel" role="alert">
          {answer().error}
        </p>
      </Show>
      <ul class="rows">
        <For each={answer().day?.repositories ?? []}>
          {(repo) => (
            <li>
              <Icon name={repo.private ? 'lock' : 'repo'} />
              <a class="cut" href={repoAddress(repo)}>
                {repo.owner}/{repo.name}
                {repo.private ? <span class="sr"> {browse.aloudPrivate}</span> : null}
              </a>
              <span class="end num">{commitsInWords(repo.commits)}</span>
            </li>
          )}
        </For>
      </ul>
    </section>
  );
}
