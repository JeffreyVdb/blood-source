import { For, Show } from 'solid-js';
import type { Change, Push, StartData } from '../../api/shapes-people';
import { accountAddress, encodePath, repoAddress, shortId } from '../../app/addresses';
import { Avatar } from '../../design/Avatar';
import { Time } from '../../design/Time';

const ROLES = { owner: 'Owner', writer: 'Writer', reader: 'Reader' };

/** Beside the repositories: what was pushed lately, and the organisations. */
export function Aside(props: { data: StartData }) {
  return (
    <div class="stack">
      <section class="sheet">
        <header>
          <h2>Recent pushes</h2>
        </header>
        <Show
          when={props.data.pushes.length > 0}
          fallback={<p class="panel muted">Nobody has pushed anything that you can see.</p>}
        >
          <ul class="pushes">
            <For each={props.data.pushes} keyed={(push) => push.id}>
              {(push) => <PushRow push={push()} />}
            </For>
          </ul>
        </Show>
      </section>
      <section class="sheet">
        <header>
          <h2>Organisations</h2>
          <a href="/org/create">New</a>
        </header>
        <Show
          when={props.data.organisations.length > 0}
          fallback={<p class="panel muted">You are not in an organisation.</p>}
        >
          <ul class="rows">
            <For each={props.data.organisations} keyed={(one) => one.name}>
              {(one) => (
                <li>
                  <Avatar account={one().name} name={one().full_name} />
                  <a class="cut" href={accountAddress(one().name)}>
                    {one().name}
                  </a>
                  <span class="end small">{ROLES[one().role]}</span>
                </li>
              )}
            </For>
          </ul>
          <Show when={props.data.more_organisations}>
            <p class="panel">
              <a href="/explore/organizations">All organisations</a>
            </p>
          </Show>
        </Show>
      </section>
      <Show when={props.data.server}>
        {(server) => (
          <p class="small muted">
            Blood Source {server().version}
            <Show when={server().commit}>
              , commit <code title={server().commit}>{shortId(server().commit)}</code>
            </Show>
            , database version {server().schema ?? 'unknown'}. Only administrators see this.
          </p>
        )}
      </Show>
    </div>
  );
}

function PushRow(props: { push: Push }) {
  const first = () => props.push.changes[0];
  const others = () => props.push.total - 1;
  return (
    <li>
      <Avatar
        account={props.push.account ?? '?'}
        name={props.push.full_name}
        agent={props.push.agent}
      />
      <div>
        <p>
          <Show when={props.push.account} fallback="Somebody">
            {(name) => <a href={accountAddress(name())}>{name()}</a>}
          </Show>{' '}
          <Show when={first()} fallback="pushed">
            {(change) => <What change={change()} push={props.push} />}
          </Show>
          <Show when={others() > 0}>
            {' '}
            and {others()} {others() === 1 ? 'other' : 'others'}
          </Show>{' '}
          in{' '}
          <a href={repoAddress(props.push)}>
            {props.push.owner}/{props.push.name}
          </a>
        </p>
        <p class="small muted">
          <Time at={props.push.at} />
        </p>
      </div>
    </li>
  );
}

/** In Git's words, with a link to what is still there. */
function What(props: { change: Change; push: Push }) {
  const verb = () => {
    const { kind, what } = props.change;
    if (what === 'deleted') return kind === 'ref' ? 'deleted' : `deleted the ${kind}`;
    if (what === 'created') return kind === 'ref' ? 'created' : `created the ${kind}`;
    if (kind === 'branch') return what === 'forced' ? 'force-pushed to' : 'pushed to';
    return kind === 'tag' ? 'moved the tag' : 'changed';
  };
  const isThere = () => props.change.what !== 'deleted' && props.change.kind !== 'ref';
  return (
    <>
      {verb()}{' '}
      <Show when={isThere()} fallback={<code>{props.change.name}</code>}>
        <a
          href={`${repoAddress(props.push)}/src/${props.change.kind}/${encodePath(props.change.name)}`}
        >
          <code>{props.change.name}</code>
        </a>
      </Show>
    </>
  );
}
