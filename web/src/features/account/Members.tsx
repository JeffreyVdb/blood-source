import * as list from '#texts/list';
import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/account';
import * as accounts from '#texts/accounts';
import * as own from '#texts/members';
import { number } from '../../app/language';
import { inWords } from '../../api/client';
import { change } from '../../api/page';
import type { ListOf, May, Member } from '../../api/shapes-people';
import { accountAddress } from '../../app/addresses';
import { useSession } from '../../app/session';
import { Avatar } from '../../design/Avatar';
import { FormError } from '../../design/Field';
import { toast } from '../../design/toast';
import { LeaveOrganisation } from './LeaveOrganisation';

/** Who is in an organisation, as far as whoever asks may know. */
export function Members(props: { organisation: string; members: ListOf<Member>; may: May }) {
  const base = () => `/org/${encodeURIComponent(props.organisation)}/settings/members`;
  return (
    <section class="sheet">
      <header>
        <h2>
          {t.members} <span class="count num">{number(props.members.total)}</span>
        </h2>
        <Show when={props.may.settings}>
          <a href={base()}>{t.manage}</a>
        </Show>
      </header>
      <Show
        when={props.members.items.length > 0}
        fallback={<p class="panel muted">{t.noMembers}</p>}
      >
        <ul class="rows">
          <For each={props.members.items} keyed={(member) => member.name}>
            {(member) => (
              <li>
                <Avatar account={member().name} name={member().full_name} agent={member().agent} />
                <a class="cut" href={accountAddress(member().name)}>
                  {member().name}
                </a>
                <Show when={member().agent}>
                  <span class="agent">{accounts.agent}</span>
                </Show>
                <Show when={props.may.role}>
                  <span class="end small">{list[member().role]}</span>
                </Show>
              </li>
            )}
          </For>
        </ul>
        <Show when={props.members.more}>
          <p class="panel small muted">
            {t.more({ count: props.members.total - props.members.items.length })}
          </p>
        </Show>
      </Show>
      <Show when={props.may.role}>
        <Mine organisation={props.organisation} may={props.may} />
      </Show>
    </section>
  );
}

/** One's own membership: whether others see it, and leaving. */
function Mine(props: { organisation: string; may: May }) {
  const { session } = useSession();
  const [wrong, setWrong] = createSignal<string>();
  const [leaving, setLeaving] = createSignal(false);
  const show = async (isPublic: boolean) => {
    const me = session().person?.name;
    if (!me) return;
    setWrong(undefined);
    try {
      await change(
        isPublic ? 'PUT' : 'DELETE',
        `/api/v1/orgs/${encodeURIComponent(props.organisation)}/public_members/${encodeURIComponent(me)}`,
        undefined,
        { forget: [accountAddress(props.organisation), accountAddress(me)] },
      );
      toast(isPublic ? t.nowPublic : t.nowHidden);
    } catch (error) {
      setWrong(inWords(error));
    }
  };
  return (
    <div class="panel membership">
      <FormError text={wrong()} />
      <label class="check">
        <input
          type="checkbox"
          checked={props.may.public}
          onChange={(event) => void show(event.currentTarget.checked)}
        />
        {t.showMe}
      </label>
      <button class="button quiet" type="button" onClick={() => setLeaving(true)}>
        {own.leave}
      </button>
      <Show when={leaving()}>
        <LeaveOrganisation organisation={props.organisation} onClose={() => setLeaving(false)} />
      </Show>
    </div>
  );
}
