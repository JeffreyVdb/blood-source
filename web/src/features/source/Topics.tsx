import { For, Show } from 'solid-js';
import * as t from '#texts/source';

/** What a repository is about, each with the way to the others about it. */
export function Topics(props: { of: string[] }) {
  return (
    <Show when={props.of.length > 0}>
      <ul class="topics" aria-label={t.topics}>
        <For each={props.of}>
          {(topic) => (
            <li>
              <a
                class="label"
                href={`/explore/repos?${new URLSearchParams({ q: topic, topic: '1' })}`}
              >
                {topic}
              </a>
            </li>
          )}
        </For>
      </ul>
    </Show>
  );
}
