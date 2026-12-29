import * as list from '#texts/list';
import { For, lazy, Loading, Show } from 'solid-js';
import * as t from '#texts/start';
import type { StartData } from '../../api/shapes-people';
import { accountAddress, shortId } from '../../app/addresses';
import { Avatar } from '../../design/Avatar';

const Pushes = lazy(() => import('./Pushes'));

/** Beside the repositories: what was pushed lately, and the organisations. */
export function Aside(props: { data: StartData }) {
  return (
    <div class="stack">
      <Loading fallback={null}>
        <Pushes items={props.data.pushes} />
      </Loading>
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
