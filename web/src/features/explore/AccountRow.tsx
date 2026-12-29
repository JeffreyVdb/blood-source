import { Show } from 'solid-js';
import * as accounts from '#texts/accounts';
import * as browse from '#texts/browse';
import * as list from '#texts/list';
import type { AccountLine } from '../../api/shapes-people';
import { accountAddress } from '../../app/addresses';
import { Avatar } from '../../design/Avatar';

/** A person, an agent or an organisation in a list. */
export function AccountRow(props: { account: AccountLine }) {
  return (
    <li>
      <Avatar
        account={props.account.name}
        name={props.account.full_name}
        agent={props.account.kind === 'agent'}
      />
      <div class="entry">
        <p class="entry-name">
          <a href={accountAddress(props.account.name)}>{props.account.name}</a>
          <Show when={props.account.full_name && props.account.full_name !== props.account.name}>
            <span class="entry-full" dir="auto">
              {props.account.full_name}
            </span>
          </Show>
          <Show when={props.account.kind === 'agent'}>
            <span class="agent">
              {props.account.agent_of
                ? accounts.agentOf({ person: props.account.agent_of })
                : accounts.agent}
            </span>
          </Show>
          <Show when={props.account.private}>
            <span class="label">{list.isPrivate}</span>
          </Show>
          <Show when={props.account.disabled}>
            <span class="label">{browse.disabled}</span>
          </Show>
        </p>
        <Show when={props.account.description}>
          <p class="entry-about" dir="auto">
            {props.account.description}
          </p>
        </Show>
      </div>
    </li>
  );
}
