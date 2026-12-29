import { For } from 'solid-js';
import * as t from '#texts/source';
import './topics.css';

/** What a repository is about, each with the way to the others about it. Loaded only for those that have topics. */
export default function Topics(props: { of: string[] }) {
  return (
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
  );
}
