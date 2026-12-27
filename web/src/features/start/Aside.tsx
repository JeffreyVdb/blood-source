import * as list from '#texts/list';
import { For, Show } from 'solid-js';
import * as t from '#texts/start';
import type { Change, Push, StartData } from '../../api/shapes-people';
import { accountAddress, encodePath, repoAddress, shortId } from '../../app/addresses';
import { Avatar } from '../../design/Avatar';
import { Time } from '../../design/Time';

/** Beside the repositories: what was pushed lately, and the organisations. */
export function Aside(props: { data: StartData }) {
  return (
    <div class="stack">
      <section class="sheet">
        <header>
          <h2>{t.pushes}</h2>
        </header>
        <Show
          when={props.data.pushes.length > 0}
          fallback={<p class="panel muted">{t.noPushes}</p>}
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
          <h2>{t.organisations}</h2>
          <a href="/org/create">{t.newOrganisationShort}</a>
        </header>
        <Show
          when={props.data.organisations.length > 0}
          fallback={<p class="panel muted">{t.noOrganisations}</p>}
        >
          <ul class="rows">
            <For each={props.data.organisations} keyed={(one) => one.name}>
              {(one) => (
                <li>
                  <Avatar account={one().name} name={one().full_name} />
                  <a class="cut" href={accountAddress(one().name)}>
                    {one().name}
                  </a>
                  <span class="end small">{list[one().role]}</span>
                </li>
              )}
            </For>
          </ul>
          <Show when={props.data.more_organisations}>
            <p class="panel">
              <a href="/explore/organizations">{t.allOrganisations}</a>
            </p>
          </Show>
        </Show>
      </section>
      <Show when={props.data.server}>
        {(server) => <p class="small muted">{aboutServer(server())}</p>}
      </Show>
    </div>
  );
}

function aboutServer({ version, commit, schema }: NonNullable<StartData['server']>) {
  const known = { version, schema: String(schema) };
  if (!commit) return schema === null ? t.serverUnknown(known) : t.server(known);
  const all = { ...known, commit: () => <code title={commit}>{shortId(commit)}</code> };
  return schema === null ? t.serverCommitUnknown(all) : t.serverCommit(all);
}

/** What a push did first, in Git's words: alone, and with others that changed with it. */
const PUSHED = {
  branch: {
    created: [t.createdBranch, t.createdBranchMore],
    deleted: [t.deletedBranch, t.deletedBranchMore],
    forced: [t.forced, t.forcedMore],
    updated: [t.pushedTo, t.pushedToMore],
  },
  tag: {
    created: [t.createdTag, t.createdTagMore],
    deleted: [t.deletedTag, t.deletedTagMore],
    forced: [t.movedTag, t.movedTagMore],
    updated: [t.movedTag, t.movedTagMore],
  },
  ref: {
    created: [t.createdRef, t.createdRefMore],
    deleted: [t.deletedRef, t.deletedRefMore],
    forced: [t.changedRef, t.changedRefMore],
    updated: [t.changedRef, t.changedRefMore],
  },
} as const;

function PushRow(props: { push: Push }) {
  const who = () => (
    <Show when={props.push.account} fallback={t.somebody}>
      {(name) => <a href={accountAddress(name())}>{name()}</a>}
    </Show>
  );
  const repo = () => (
    <a href={repoAddress(props.push)}>
      {props.push.owner}/{props.push.name}
    </a>
  );
  const what = () => {
    const [first] = props.push.changes;
    if (!first) return t.pushed({ who, repo });
    const [alone, more] = PUSHED[first.kind][first.what];
    const ref = () => <Ref change={first} push={props.push} />;
    const count = props.push.total - 1;
    return count > 0 ? more({ who, ref, repo, count }) : alone({ who, ref, repo });
  };
  return (
    <li>
      <Avatar
        account={props.push.account ?? '?'}
        name={props.push.full_name}
        agent={props.push.agent}
      />
      <div>
        <p>{what()}</p>
        <p class="small muted">
          <Time at={props.push.at} />
        </p>
      </div>
    </li>
  );
}

/** The name of a branch or tag, with a link to it if it is still there. */
function Ref(props: { change: Change; push: Push }) {
  const isThere = () => props.change.what !== 'deleted' && props.change.kind !== 'ref';
  return (
    <Show when={isThere()} fallback={<code>{props.change.name}</code>}>
      <a
        href={`${repoAddress(props.push)}/src/${props.change.kind}/${encodePath(props.change.name)}`}
      >
        <code>{props.change.name}</code>
      </a>
    </Show>
  );
}
