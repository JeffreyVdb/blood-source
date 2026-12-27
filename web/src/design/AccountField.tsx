import { createSignal, createUniqueId, For, Show } from 'solid-js';
import * as t from '#texts/fields';
import * as accounts from '#texts/accounts';
import { getJson } from '../api/client';
import { BASE } from '../api/page';
import { Avatar } from './Avatar';
import { Icon } from './Icon';

interface Candidate {
  name: string;
  full_name: string;
  agent_of: string | null;
  is_member: boolean;
}

/** Between two letters, so that not each of them is a question. */
const TYPING_MS = 80;

/**
 * The name of a person or an agent, with those it could be below. The arrow keys go through them,
 * Enter takes one, and Escape closes the list. Any name can be typed too: the server says whether
 * there is such an account.
 */
export function AccountField(props: {
  name: string;
  label: string;
  hint?: string;
  error?: string;
  /** Marks those who are in this organisation already. */
  organisation?: string;
}) {
  const id = createUniqueId();
  const [found, setFound] = createSignal<Candidate[]>([]);
  const [at, setAt] = createSignal(-1);
  let field: HTMLInputElement | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let asked = 0;

  const close = () => {
    clearTimeout(timer);
    // An answer that is still on its way opens nothing any more.
    asked += 1;
    setFound([]);
    setAt(-1);
  };
  const ask = async (text: string) => {
    const now = (asked += 1);
    const query = new URLSearchParams({ q: text });
    if (props.organisation) query.set('organisation', props.organisation);
    try {
      const accounts = await getJson(`${BASE}/find/accounts?${query}`, {
        read: (json) => (json as { accounts: Candidate[] }).accounts,
      });
      if (now !== asked) return;
      setFound(accounts);
      setAt(-1);
    } catch {
      // The field works without suggestions.
      if (now === asked) close();
    }
  };
  const onInput = () => {
    clearTimeout(timer);
    const text = field?.value.trim() ?? '';
    if (text) timer = setTimeout(() => void ask(text), TYPING_MS);
    else close();
  };
  const take = (candidate: Candidate | undefined) => {
    if (!candidate || !field) return;
    field.value = candidate.name;
    close();
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const count = found().length;
    if (event.isComposing || count === 0) return;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const next = at() + (event.key === 'ArrowDown' ? 1 : -1);
      setAt(next >= count ? 0 : next < 0 ? count - 1 : next);
    } else if (event.key === 'Enter' && at() >= 0) {
      event.preventDefault();
      take(found()[at()]);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      close();
    }
  };

  return (
    <div class="field">
      <label for={props.name}>{props.label}</label>
      <div class="suggest">
        <input
          ref={(element) => (field = element)}
          class="input"
          id={props.name}
          name={props.name}
          type="text"
          role="combobox"
          aria-expanded={found().length > 0 ? 'true' : 'false'}
          aria-controls={id}
          aria-autocomplete="list"
          aria-activedescendant={at() >= 0 ? `${id}-${at()}` : undefined}
          aria-invalid={props.error ? 'true' : undefined}
          aria-describedby={`${props.name}-note`}
          autocomplete="off"
          autocapitalize="none"
          autocorrect="off"
          spellcheck="false"
          onInput={onInput}
          onKeyDown={onKeyDown}
          onBlur={close}
        />
        <ul
          class="suggest-list sheet float"
          id={id}
          role="listbox"
          aria-label={t.accountsThatFit}
          hidden={found().length === 0}
          // The field keeps the focus.
          onMouseDown={(event) => event.preventDefault()}
        >
          <For each={found()}>
            {(one, place) => (
              <li
                id={`${id}-${place()}`}
                role="option"
                aria-selected={at() === place() ? 'true' : 'false'}
                onPointerMove={() => setAt(place())}
                onClick={() => take(one)}
              >
                <Avatar account={one.name} name={one.full_name} agent={one.agent_of !== null} />
                <strong class="cut">{one.name}</strong>
                <span class="cut muted small" dir="auto">
                  {one.full_name === one.name ? '' : one.full_name}
                </span>
                <Show when={one.agent_of}>
                  <span class="agent">{accounts.agentOf({ person: one.agent_of ?? '' })}</span>
                </Show>
                <Show when={one.is_member}>
                  <span class="label">{t.member}</span>
                </Show>
              </li>
            )}
          </For>
        </ul>
      </div>
      <div class="note" id={`${props.name}-note`} role="alert">
        <Show when={props.error} fallback={<p class="hint">{props.hint}</p>}>
          <p class="error">
            <Icon name="issue" />
            {props.error}
          </p>
        </Show>
      </div>
    </div>
  );
}
