import { createSignal, flush, For, Show } from 'solid-js';
import * as t from '#texts/branch-rules';
import { getJson } from '../../api/client';
import type { Repo } from '../../api/shapes';
import { Icon } from '../../design/Icon';
import { Chooser, type Option } from '../discussion/Chooser';
import { personOption } from '../discussion/choices';
import { repoApi } from './api';
import { isTeam, nameOfKey, teamKey } from './rules';

interface User {
  login: string;
  full_name: string;
}

/** Those who may write, and the teams of the organisation if one owns the repository. */
async function load(repo: Repo, chosen: string[]): Promise<Option[]> {
  const [people, teams] = await Promise.all([
    getJson(`${repoApi(repo)}/assignees`, { read: (json) => json as User[] }),
    repo.owner_kind === 'organisation'
      ? getJson(`/api/v1/orgs/${encodeURIComponent(repo.owner)}/teams?limit=50`, {
          read: (json) => json as { name: string }[],
        })
      : [],
  ]);
  const all: Option[] = [
    ...people.map(({ login, full_name: name }) =>
      personOption({ account: login, name: name || login, agent: false }),
    ),
    ...teams.map(({ name }) => ({ key: teamKey(name), words: t.team({ name }) })),
  ];
  // Somebody who may not write any more is still in the rule, and can be taken out.
  const gone = chosen.filter((key) => !all.some((one) => one.key === key));
  return [...gone.map((key) => ({ key, words: nameOfKey(key) })), ...all];
}

/** A list of people and teams in a form. What is chosen is sent as JSON in the field `name`. */
export function ListedField(props: {
  repo: Repo;
  name: string;
  label: string;
  listed: string[];
  error?: string;
}) {
  const [chosen, setChosen] = createSignal<string[]>();
  const listed = () => chosen() ?? props.listed;
  let field!: HTMLInputElement;
  const choose = (keys: string[]) => {
    setChosen(keys);
    flush();
    // The form knows from this that something in it changed.
    field.dispatchEvent(new Event('input', { bubbles: true }));
  };
  return (
    <div class="listed">
      <input
        type="hidden"
        name={props.name}
        value={JSON.stringify(listed())}
        ref={(element) => (field = element)}
      />
      <Show when={listed().length > 0} fallback={<p class="muted">{t.nobodyListed}</p>}>
        <ul class="chips" aria-label={props.label}>
          <For each={listed()}>
            {(key) => (
              <li class="chip">
                <Icon name={isTeam(key) ? 'people' : 'person'} />
                <span>{isTeam(key) ? t.team({ name: nameOfKey(key) }) : key}</span>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <Chooser
        label={props.label}
        class="button quiet"
        button={t.choosePeople}
        many
        chosen={listed()}
        load={() => load(props.repo, listed())}
        onChoose={choose}
        none={t.nobodyToChoose}
      />
      <Show when={props.error}>
        <p class="error">
          <Icon name="issue" />
          {props.error}
        </p>
      </Show>
    </div>
  );
}
