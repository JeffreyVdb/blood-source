import type { JSX } from '@solidjs/web';
import { useBeforeLeave, useLocation, type BeforeLeaveEventArgs } from '@solidjs/router';
import { createSignal, createUniqueId, onSettled, Show, untrack } from 'solid-js';
import * as t from '#texts/settings';
import * as fields from '#texts/fields';
import type { Email } from '../../api/shapes-settings';
import { createForm } from '../../app/form';
import { CopyButton } from '../../design/CopyButton';
import { Dialog } from '../../design/Dialog';
import { FormError, PasswordField, SendButton } from '../../design/Field';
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
  id?: string;
  title: string;
  /** What it means, in a sentence or two. */
  about?: JSX.Element;
  children?: JSX.Element;
}) {
  const id = createUniqueId();
  return (
    <section class="setting" aria-labelledby={props.id ?? id}>
      <h2 class="title" id={props.id ?? id} tabindex="-1">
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
        ? { at: 'confirm-password', text: t.enterPassword }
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
      error.code === 'wrong-password' && props.password
        ? { at: 'confirm-password', text: t.wrongPassword }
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
            label={t.yourPassword}
            autocomplete="current-password"
            error={at('confirm-password')}
          />
        </Show>
        <div class="choices">
          <SendButton busy={busy()}>{props.action}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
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
  /** Instead of a label: the ids of what says which one, read out after the words. */
  about?: string;
  onClick: () => void;
  children: JSX.Element;
}) {
  const id = createUniqueId();
  return (
    <button
      class="button quiet"
      type="button"
      id={props.about && id}
      aria-label={props.label}
      aria-labelledby={props.about && `${id} ${props.about}`}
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

/** Whether an address is confirmed: with a sign and in words. */
export function EmailState(props: { email: Email }) {
  return (
    <span class="muted email-state">
      <Icon name={props.email.confirmed_at ? 'check' : 'issue'} />
      {props.email.confirmed_at ? t.confirmed : t.notConfirmed}
    </span>
  );
}

/** Asks somebody who goes elsewhere with something in a form that was not saved. */
export function AskBeforeLeaving() {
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
    <Show when={leaving()} keyed>
      {(event) => (
        <Dialog title={t.leaveTitle} onClose={() => setLeaving(undefined)}>
          <p>{t.leaveAbout}</p>
          <div class="choices">
            <button class="button" type="button" onClick={() => setLeaving(undefined)}>
              {t.stay}
            </button>
            <button
              class="button quiet"
              type="button"
              onClick={() => {
                setLeaving(undefined);
                event.retry(true);
              }}
            >
              {t.leave}
            </button>
          </div>
        </Dialog>
      )}
    </Show>
  );
}
