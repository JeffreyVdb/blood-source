import { createSignal, createUniqueId, For, onSettled, Show } from 'solid-js';
import { badText, getJson } from '../../api/client';
import { BASE, change } from '../../api/page';
import { readText } from '../../api/session';
import type { Token } from '../../api/shapes-settings';
import { useSession } from '../../app/session';
import { Choices, FormError, SelectField, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, ShownOnce } from '../settings/parts';
import { accountApi, changeHere, HERE } from './api';
import { ADMIN, AREAS, scopesInWords, UNUSED, type Area } from './scopes';

/** The access tokens of an account: one's own, or an agent. */
export function TokenList(props: { account: string; tokens: Token[]; none: string }) {
  const [removing, setRemoving] = createSignal<Token>();
  return (
    <>
      <Show when={props.tokens.length > 0} fallback={<p class="muted">{props.none}</p>}>
        <ul class="sheet rows things">
          <For each={props.tokens} keyed={(token) => token.id}>
            {(token) => (
              <li>
                <div class="thing">
                  <span class="thing-name">
                    <bdi>{token().name}</bdi>
                    <code class="muted">…{token().last_eight}</code>
                  </span>
                  <span>{scopesInWords(token().scopes)}</span>
                  <Show when={token().repositories}>
                    {(names) => (
                      <span class="muted">
                        {names().length > 0
                          ? `Only in ${names().join(', ')}`
                          : 'Only in repositories that you can no longer see'}
                      </span>
                    )}
                  </Show>
                  <span class="muted">
                    <Show when={token().last_used_at} fallback="Never used">
                      {(at) => (
                        <>
                          Last used <Time at={at()} />
                        </>
                      )}
                    </Show>
                    , <Ends at={token().expires_at} />
                  </span>
                </div>
                <ActButton
                  label={`Delete the token ${token().name}`}
                  onClick={() => setRemoving(token())}
                >
                  Delete
                </ActButton>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <Show when={removing()} keyed>
        {(token) => (
          <Confirm
            title="Delete this token?"
            action="Delete the token"
            act={() => changeHere('DELETE', `${accountApi(props.account)}/tokens/${token.id}`)}
            done="The token is deleted."
            onClose={() => setRemoving(undefined)}
          >
            <p>
              Whatever uses <strong>{token.name}</strong> stops working at once. This can’t be
              undone, but you can make a new token.
            </p>
          </Confirm>
        )}
      </Show>
    </>
  );
}

function Ends(props: { at: string | null }) {
  return (
    <Show when={props.at} fallback="has no end">
      {(at) => (
        <>
          {Date.parse(at()) < Date.now() ? 'ended ' : 'ends '}
          <Time at={at()} />
        </>
      )}
    </Show>
  );
}

const PURPOSES = [
  {
    value: 'read',
    words: 'Read repositories',
    hint: 'Clone and fetch, and ask the API about them.',
  },
  {
    value: 'write',
    words: 'Read and write repositories',
    hint: 'Also push, and change repositories through the API.',
  },
  { value: 'choose', words: 'Something else', hint: 'Choose for each part of the server.' },
];
const LIFETIMES = [
  { value: '30', words: '30 days' },
  { value: '90', words: '90 days' },
  { value: '365', words: 'A year' },
  { value: '', words: 'No end' },
];

const SCOPE = 'scope-';

export function AddToken(props: { account: string; agent?: boolean }) {
  const { session } = useSession();
  const [purpose, setPurpose] = createSignal('read');
  const [chosen, setChosen] = createSignal<Found[]>([]);
  const [limited, setLimited] = createSignal(false);
  const [made, setMade] = createSignal<{ name: string; token: string }>();

  const scopesOf = (values: Record<string, string>) =>
    purpose() === 'choose'
      ? Object.entries(values)
          .filter(([name, access]) => name.startsWith(SCOPE) && access)
          .map(([name, access]) => `${access}:${name.slice(SCOPE.length)}`)
      : [`${purpose()}:repository`];

  const { busy, at, submit, keep } = createSettingsForm<'token-name' | 'days' | 'token-repository'>(
    {
      check: (values) => {
        if (!values['token-name'].trim())
          return { at: 'token-name', text: 'Enter a name that says what the token is for.' };
        if (scopesOf(values).length === 0)
          return { at: 'form', text: 'Choose at least one thing that the token may do.' };
        if (limited() && chosen().length === 0)
          return { at: 'token-repository', text: 'Add at least one repository.' };
        return undefined;
      },
      send: async (values) => {
        const name = values['token-name'].trim();
        const token = await change(
          'POST',
          `${accountApi(props.account)}/tokens`,
          {
            name,
            scopes: scopesOf(values),
            ...(values.days ? { days: Number(values.days) } : {}),
            ...(limited() ? { repositories: chosen().map(({ id }) => id) } : {}),
          },
          { forget: [HERE], read: (json) => readText(json, 'token') },
        );
        setMade({ name, token });
        setPurpose('read');
        setChosen([]);
        setLimited(false);
      },
      adds: true,
      explain: (error) =>
        [409, 422].includes(error.status)
          ? {
              at:
                badText(error) === 'token-name' || error.code === 'token-name-taken'
                  ? 'token-name'
                  : 'form',
              text: error.message,
            }
          : undefined,
    },
  );

  return (
    <>
      <Show when={made()} keyed>
        {(made) => (
          <ShownOnce
            title={`The token ${made.name} is made.`}
            about="Copy it now. It is not shown again."
            text={made.token}
            copy="Copy the token"
          />
        )}
      </Show>
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="token-name"
          label="Name"
          hint="What it is for, such as “backup” or “laptop”."
          error={at('token-name')}
        />
        <div onChange={(event) => pick(event, 'purpose', setPurpose)}>
          <Choices name="purpose" label="What it may do" value={purpose()} options={PURPOSES} />
        </div>
        <Show when={purpose() === 'choose'}>
          <Scopes admin={!props.agent && Boolean(session().person?.is_admin)} />
        </Show>
        <div onChange={(event) => pick(event, 'where', (value) => setLimited(value === 'some'))}>
          <Choices
            name="where"
            label="Where"
            value={limited() ? 'some' : 'all'}
            options={[
              {
                value: 'all',
                words: props.agent
                  ? 'All repositories that the agent can use'
                  : 'All repositories that you can use',
                hint: 'Also those that come later.',
              },
              { value: 'some', words: 'Only some repositories' },
            ]}
          />
        </div>
        <Show when={limited()}>
          <RepositoryPicker
            chosen={chosen()}
            setChosen={setChosen}
            error={at('token-repository')}
          />
        </Show>
        <SelectField
          name="days"
          label="How long it is valid"
          value="90"
          options={LIFETIMES}
          error={at('days')}
        />
        <SendButton busy={busy()}>Make the token</SendButton>
      </form>
    </>
  );
}

function pick(event: Event, name: string, take: (value: string) => void) {
  const field = event.target as HTMLInputElement;
  if (field.name === name) take(field.value);
}

/** Every scope there is, one line for each part of the server. */
function Scopes(props: { admin: boolean }) {
  return (
    <fieldset class="scopes">
      <legend>Parts of the server</legend>
      <For each={props.admin ? [...AREAS, ADMIN] : AREAS}>{(area) => <Scope area={area} />}</For>
      <details>
        <summary>Scopes that change nothing yet</summary>
        <p class="hint">
          This server does not have these parts yet. Some programs insist on having the scope.
        </p>
        <For each={UNUSED}>{(area) => <Scope area={area} />}</For>
      </details>
    </fieldset>
  );
}

function Scope(props: { area: Area }) {
  const id = () => `${SCOPE}${props.area.name}`;
  return (
    <div class="scope">
      <label for={id()}>
        {props.area.words}
        <Show when={props.area.about}>
          <span class="hint">{props.area.about}</span>
        </Show>
      </label>
      <select class="input" id={id()} name={id()}>
        <option value="">Nothing</option>
        <option value="read">Read</option>
        <option value="write">Read and write</option>
      </select>
    </div>
  );
}

interface Found {
  id: number;
  name: string;
}

/** Finds repositories by a part of their name, and collects them. */
function RepositoryPicker(props: {
  chosen: Found[];
  setChosen: (chosen: Found[]) => void;
  error?: string;
}) {
  const list = createUniqueId();
  const [hits, setHits] = createSignal<string[]>([]);
  const [wrong, setWrong] = createSignal<string>();
  let box: HTMLElement | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let asked = 0;
  onSettled(() => () => clearTimeout(timer));

  const find = (text: string) => {
    clearTimeout(timer);
    const mine = ++asked;
    timer = setTimeout(async () => {
      try {
        const found = await getJson(
          `${BASE}/find/repositories?q=${encodeURIComponent(text.trim())}`,
          {
            read: (json) =>
              (json as { repositories: { owner: string; name: string }[] }).repositories,
          },
        );
        if (mine === asked) setHits(found.map(({ owner, name }) => `${owner}/${name}`));
      } catch {
        // It only helps to find a name. Adding it says what is wrong.
      }
    }, 120);
  };

  const add = async () => {
    const field = box?.querySelector('input');
    const [owner, name, ...rest] = (field?.value.trim() ?? '').split('/');
    setWrong(undefined);
    if (!field || !owner || !name || rest.length > 0) {
      setWrong('Enter the owner and the name, such as ada/engine.');
      field?.focus();
      return;
    }
    try {
      const path = `/api/v1/repos/${encodeURIComponent(owner)}/${encodeURIComponent(name)}`;
      const found = await getJson(path, {
        read: (json) => {
          const { id, full_name } = json as { id: number; full_name: string };
          return { id, name: full_name };
        },
      });
      if (!props.chosen.some(({ id }) => id === found.id))
        props.setChosen([...props.chosen, found]);
      field.value = '';
    } catch {
      setWrong('There is no repository with this name that you can see.');
    }
    field.focus();
  };

  return (
    <div class="collected">
      <div
        class="line-form"
        ref={(element) => (box = element)}
        onInput={(event) => find((event.target as HTMLInputElement).value)}
        onKeyDown={(event) => {
          if (event.key !== 'Enter' || !(event.target instanceof HTMLInputElement)) return;
          event.preventDefault();
          void add();
        }}
      >
        <TextField
          name="token-repository"
          label="Repository"
          placeholder="owner/name"
          exact
          list={list}
          error={wrong() ?? props.error}
        />
        <datalist id={list}>
          <For each={hits()}>{(name) => <option value={name} />}</For>
        </datalist>
        <button class="button quiet" type="button" onClick={() => void add()}>
          Add
        </button>
      </div>
      <Show when={props.chosen.length > 0}>
        <ul class="collected-list" aria-label="Repositories of the token">
          <For each={props.chosen}>
            {(repository) => (
              <li class="label">
                {repository.name}
                <button
                  type="button"
                  aria-label={`Take out ${repository.name}`}
                  onClick={() => {
                    props.setChosen(props.chosen.filter(({ id }) => id !== repository.id));
                    box?.querySelector('input')?.focus();
                  }}
                >
                  <Icon name="close" />
                </button>
              </li>
            )}
          </For>
        </ul>
      </Show>
    </div>
  );
}
