import { createSignal, createUniqueId, For, onSettled, Show } from 'solid-js';
import * as t from '#texts/account-settings';
import * as settings from '#texts/settings';
import { badText, getJson } from '../../api/client';
import { BASE, change } from '../../api/page';
import { readText } from '../../api/session';
import type { Token } from '../../api/shapes-settings';
import { list } from '../../app/language';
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
                          ? t.onlyIn({ repositories: list(names()) })
                          : t.onlyInUnseen}
                      </span>
                    )}
                  </Show>
                  <span class="muted">
                    <Use token={token()} />
                  </span>
                </div>
                <ActButton
                  label={t.deleteToken({ name: token().name })}
                  onClick={() => setRemoving(token())}
                >
                  {t.deleteOne}
                </ActButton>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <Show when={removing()} keyed>
        {(token) => (
          <Confirm
            title={t.deleteTokenTitle}
            action={t.deleteTheToken}
            act={() => changeHere('DELETE', `${accountApi(props.account)}/tokens/${token.id}`)}
            done={t.tokenDeleted}
            onClose={() => setRemoving(undefined)}
          >
            <p>{t.deleteTokenAbout({ token: () => <strong>{token.name}</strong> })}</p>
          </Confirm>
        )}
      </Show>
    </>
  );
}

/** When a token was used, and until when it is valid. */
function Use(props: { token: Token }) {
  const words = () => {
    const { last_used_at, expires_at } = props.token;
    const used = () => <Time at={last_used_at ?? ''} />;
    const end = () => <Time at={expires_at ?? ''} />;
    if (!expires_at) return last_used_at ? t.tokenUsedNoEnd({ used }) : t.tokenNotUsedNoEnd;
    const isOver = Date.parse(expires_at) < Date.now();
    if (!last_used_at) return isOver ? t.tokenNotUsedEnded({ end }) : t.tokenNotUsedEnds({ end });
    return isOver ? t.tokenUsedEnded({ used, end }) : t.tokenUsedEnds({ used, end });
  };
  return <>{words()}</>;
}

const PURPOSES = [
  {
    value: 'read',
    words: t.mayRead,
    hint: t.mayReadHint,
  },
  {
    value: 'write',
    words: t.mayWrite,
    hint: t.mayWriteHint,
  },
  { value: 'choose', words: t.mayElse, hint: t.mayElseHint },
];
const LIFETIMES = [
  { value: '30', words: t.days({ count: 30 }) },
  { value: '90', words: t.days({ count: 90 }) },
  { value: '365', words: t.aYear },
  { value: '', words: t.noEnd },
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
        if (!values['token-name'].trim()) return { at: 'token-name', text: t.enterTokenName };
        if (scopesOf(values).length === 0) return { at: 'form', text: t.chooseScope };
        if (limited() && chosen().length === 0)
          return { at: 'token-repository', text: t.addRepository };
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
      },
      adds: () => {
        setPurpose('read');
        setChosen([]);
        setLimited(false);
      },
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
            title={t.tokenMade({ name: made.name })}
            about={t.copyNow}
            text={made.token}
            copy={t.copyToken}
          />
        )}
      </Show>
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="token-name"
          label={t.name}
          hint={t.tokenNameHint}
          error={at('token-name')}
        />
        <div onChange={(event) => pick(event, 'purpose', setPurpose)}>
          <Choices name="purpose" label={t.mayDo} value={purpose()} options={PURPOSES} />
        </div>
        <Show when={purpose() === 'choose'}>
          <Scopes admin={!props.agent && Boolean(session().person?.is_admin)} />
        </Show>
        <div onChange={(event) => pick(event, 'where', (value) => setLimited(value === 'some'))}>
          <Choices
            name="where"
            label={t.where}
            value={limited() ? 'some' : 'all'}
            options={[
              {
                value: 'all',
                words: props.agent ? t.everywhereOfAgent : t.everywhere,
                hint: t.everywhereHint,
              },
              { value: 'some', words: t.somewhere },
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
          label={t.lifetime}
          value="90"
          options={LIFETIMES}
          error={at('days')}
        />
        <SendButton busy={busy()}>{t.makeToken}</SendButton>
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
      <legend>{t.parts}</legend>
      <For each={props.admin ? [...AREAS, ADMIN] : AREAS}>{(area) => <Scope area={area} />}</For>
      <details>
        <summary>{t.unusedScopes}</summary>
        <p class="hint">{t.unusedScopesHint}</p>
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
        <option value="">{t.accessNone}</option>
        <option value="read">{t.accessRead}</option>
        <option value="write">{t.accessWrite}</option>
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
  const names = createUniqueId();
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
      setWrong(t.enterOwnerAndName);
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
      setWrong(t.noRepository);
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
          label={t.repository}
          placeholder={t.ownerAndName}
          exact
          list={names}
          error={wrong() ?? props.error}
        />
        <datalist id={names}>
          <For each={hits()}>{(name) => <option value={name} />}</For>
        </datalist>
        <button class="button quiet" type="button" onClick={() => void add()}>
          {settings.add}
        </button>
      </div>
      <Show when={props.chosen.length > 0}>
        <ul class="collected-list" aria-label={t.tokenRepositories}>
          <For each={props.chosen}>
            {(repository) => (
              <li class="label">
                {repository.name}
                <button
                  type="button"
                  aria-label={t.takeOut({ name: repository.name })}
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
