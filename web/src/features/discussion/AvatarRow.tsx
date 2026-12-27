import { For, Show } from 'solid-js';
import * as t from '#texts/discussion';
import type { Someone } from '../../api/shapes';
import { listInWords, number } from '../../app/language';
import { Avatar } from '../../design/Avatar';
import './discussion.css';

/** A few people as cells that overlap. Their names are said and shown by `words`. */
export function AvatarRow(props: {
  people: Someone[];
  most?: number;
  /** A sentence with their names: 'Assigned to Ada and Bo'. */
  words: (names: string) => string;
}) {
  const most = () => props.most ?? 3;
  const words = () => props.words(listInWords(props.people.map(nameOf)));
  return (
    <Show when={props.people.length > 0}>
      <span class="avatar-row" title={words()}>
        <For each={props.people.slice(0, most())} keyed={(one) => one.account ?? one.name}>
          {(one) => (
            <Avatar account={one().account ?? one().name} name={one().name} agent={one().agent} />
          )}
        </For>
        <Show when={props.people.length > most()}>
          <span class="avatar-rest" aria-hidden="true">
            +{number(props.people.length - most())}
          </span>
        </Show>
        <span class="sr">{words()}</span>
      </span>
    </Show>
  );
}

/** What somebody is called. An account that was deleted has no name any more. */
export const nameOf = (one: Someone) => one.name || t.deletedAccount;
