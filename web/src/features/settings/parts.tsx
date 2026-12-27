import type { JSX } from '@solidjs/web';
import { useBeforeLeave, useLocation, type BeforeLeaveEventArgs } from '@solidjs/router';
import { createSignal, createUniqueId, For, onSettled, Show, untrack } from 'solid-js';
import { getJson } from '../../api/client';
import { createForm } from '../../app/form';
import { CopyButton } from '../../design/CopyButton';
import { Dialog } from '../../design/Dialog';
import { FormError, PasswordField, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Tabs, type Tab } from '../../design/Tabs';
import { toast } from '../../design/toast';
import { keepPlace } from './act';
import { hasUnsaved } from './form';
import './settings.css';

/** The sections of some settings beside the one that is open. On a phone they are above it. */
export function Sections(props: { label: string; sections: Tab[]; children: JSX.Element }) {
  return (
    <div class="settings">
      <Tabs label={props.label} tabs={props.sections} />
      <div class="settings-main">{props.children}</div>
      <AskBeforeLeaving />
    </div>
  );
}

/** One thing that can be set, with its heading. */
export function Part(props: {
  title: string;
  /** What it means, in a sentence or two. */
  about?: JSX.Element;
  children?: JSX.Element;
}) {
  const id = createUniqueId();
  return (
    <section class="setting" aria-labelledby={id}>
      <h2 class="title" id={id} tabindex="-1">
        {props.title}
      </h2>
      <Show when={props.about}>
        <p class="prose muted">{props.about}</p>
      </Show>
      {props.children}
    </section>
  );
}

/** Why something is not offered, instead of the form for it. */
export function NotOffered(props: { children: JSX.Element }) {
  return (
    <p class="not-offered prose">
      <Icon name="lock" />
      <span>{props.children}</span>
    </p>
  );
}

/** Asks before something that takes a moment to repair, or that shows something to others. */
export function Confirm(props: {
  title: string;
  children: JSX.Element;
  /** The words on the button: 'Delete the token'. */
  action: string;
  act: (password: string) => Promise<unknown>;
  /** What to say when it worked. */
  done?: string;
  /** The account has a password, and this needs it once more. */
  password?: boolean;
  onClose: () => void;
}) {
  const back = keepPlace();
  const { busy, at, submit } = createForm<'confirm-password'>({
    check: (values) =>
      props.password && !values['confirm-password']
        ? { at: 'confirm-password', text: 'Enter your password.' }
        : undefined,
    send: async (values) => {
      // Afterwards the dialog may be gone, and its properties with it.
      const { done, onClose, act } = untrack(() => ({ ...props }));
      await act(values['confirm-password'] ?? '');
      onClose();
      if (done) toast(done);
      setTimeout(back);
    },
    explain: (error) =>
      error.status === 401 && props.password
        ? { at: 'confirm-password', text: 'This is not your password.' }
        : undefined,
  });
  return (
    <Dialog title={props.title} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <div class="confirm-words">{props.children}</div>
        <Show when={props.password}>
          <PasswordField
            name="confirm-password"
            label="Your password"
            autocomplete="current-password"
            error={at('confirm-password')}
          />
        </Show>
        <div class="choices">
          <SendButton busy={busy()}>{props.action}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            Cancel
          </button>
        </div>
      </form>
    </Dialog>
  );
}

/** A button that turns while it does something, for the end of a row. */
export function ActButton(props: {
  busy?: boolean;
  /** For a screen reader, when the words alone don't say which one: 'Remove bo'. */
  label?: string;
  onClick: () => void;
  children: JSX.Element;
}) {
  return (
    <button
      class="button quiet"
      type="button"
      aria-label={props.label}
      aria-busy={props.busy ? 'true' : 'false'}
      onClick={() => props.onClick()}
    >
      <Show when={props.busy}>
        <Icon name="wait" />
      </Show>
      {props.children}
    </button>
  );
}

/** Something that the server says only once, such as a token. */
export function ShownOnce(props: { title: string; text: string; copy: string; about: string }) {
  let box: HTMLElement | undefined;
  onSettled(() => box?.focus());
  return (
    <div
      class="shown-once"
      ref={(element) => (box = element)}
      tabindex="-1"
      role="group"
      aria-label={props.title}
    >
      <p>
        <strong>{props.title}</strong> {props.about}
      </p>
      <div class="shown-once-line">
        <code>{props.text}</code>
        <CopyButton text={props.text} label={props.copy} />
      </div>
    </div>
  );
}

/** A field for the name of somebody, with those who fit below it. */
export function PersonField(props: {
  name: string;
  label: string;
  hint?: string;
  error?: string;
}) {
  const id = createUniqueId();
  const [found, setFound] = createSignal<Account[]>([]);
  let asked = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  onSettled(() => () => clearTimeout(timer));

  const find = (text: string) => {
    clearTimeout(timer);
    const mine = ++asked;
    if (!text.trim()) return;
    timer = setTimeout(async () => {
      try {
        const people = await getJson(
          `/api/v1/users/search?limit=10&q=${encodeURIComponent(text.trim())}`,
          { read: (json) => (json as { data: Account[] }).data },
        );
        if (mine === asked) setFound(people);
      } catch {
        // It only helps to find a name. Sending the form says what is wrong with it.
      }
    }, 120);
  };

  return (
    <div onInput={(event) => find((event.target as HTMLInputElement).value)}>
      <TextField
        name={props.name}
        label={props.label}
        hint={props.hint}
        error={props.error}
        list={id}
        exact
      />
      <datalist id={id}>
        <For each={found()}>
          {(account) => <option value={account.login}>{account.full_name}</option>}
        </For>
      </datalist>
    </div>
  );
}

interface Account {
  login: string;
  full_name: string;
}

/** Asks somebody who goes elsewhere with something in a form that was not saved. */
function AskBeforeLeaving() {
  const location = useLocation();
  const [leaving, setLeaving] = createSignal<BeforeLeaveEventArgs>();

  useBeforeLeave((event) => {
    if (event.defaultPrevented || !hasUnsaved()) return;
    // Another page of the same list leaves the forms as they are.
    if (typeof event.to === 'string') {
      if (new URL(event.to, window.location.href).pathname === location.pathname) return;
    }
    event.preventDefault();
    setLeaving(() => event);
  });
  onSettled(() => {
    const ask = (event: BeforeUnloadEvent) => {
      if (hasUnsaved()) event.preventDefault();
    };
    window.addEventListener('beforeunload', ask);
    return () => window.removeEventListener('beforeunload', ask);
  });

  return (
    <Show when={leaving()}>
      {(event) => (
        <Dialog title="Leave without saving?" onClose={() => setLeaving(undefined)}>
          <p>What you typed on this page is not saved. If you leave, it is gone.</p>
          <div class="choices">
            <button class="button" type="button" onClick={() => setLeaving(undefined)}>
              Stay here
            </button>
            <button
              class="button quiet"
              type="button"
              onClick={() => {
                const { retry } = event();
                setLeaving(undefined);
                retry(true);
              }}
            >
              Leave without saving
            </button>
          </div>
        </Dialog>
      )}
    </Show>
  );
}
