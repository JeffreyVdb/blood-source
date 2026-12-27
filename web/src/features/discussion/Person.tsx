import { Show } from 'solid-js';
import type { Someone } from '../../api/shapes';
import { accountAddress } from '../../app/addresses';
import { Avatar } from '../../design/Avatar';
import { nameOf } from './AvatarRow';

/** Somebody in a sentence: their name, which leads to them if they are still here. */
export function Person(props: { of: Someone; cell?: boolean }) {
  return (
    <span class="person">
      <Show when={props.cell}>
        <Avatar account={props.of.account ?? ''} name={props.of.name} agent={props.of.agent} />
      </Show>
      <Show when={props.of.account} fallback={<strong>{nameOf(props.of)}</strong>}>
        {(account) => (
          <a href={accountAddress(account())} title={account()} dir="auto">
            {nameOf(props.of)}
          </a>
        )}
      </Show>
    </span>
  );
}
