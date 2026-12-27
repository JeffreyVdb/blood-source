import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/account-settings';
import { badText } from '../../api/client';
import type { Key } from '../../api/shapes-settings';
import { FormError, SendButton, TextArea, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm } from '../settings/parts';
import { accountApi, changeHere } from './api';

/** The SSH keys of an account: one's own, or an agent. */
export function KeyList(props: { account: string; keys: Key[]; none: string }) {
  const [removing, setRemoving] = createSignal<Key>();
  return (
    <>
      <Show when={props.keys.length > 0} fallback={<p class="muted">{props.none}</p>}>
        <ul class="sheet rows things">
          <For each={props.keys} keyed={(key) => key.id}>
            {(key) => (
              <li>
                <div class="thing">
                  <span class="thing-name">
                    <bdi>{key().title}</bdi>
                  </span>
                  <code>
                    {key().kind} {key().fingerprint}
                  </code>
                  <span class="muted">
                    <Show
                      when={key().last_used_at}
                      fallback={t.keyNotUsed({ time: () => <Time at={key().created_at} /> })}
                    >
                      {(at) =>
                        t.keyUsed({
                          added: () => <Time at={key().created_at} />,
                          used: () => <Time at={at()} />,
                        })
                      }
                    </Show>
                  </span>
                </div>
                <ActButton
                  label={t.deleteKey({ name: key().title })}
                  onClick={() => setRemoving(key())}
                >
                  {t.deleteOne}
                </ActButton>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <Show when={removing()} keyed>
        {(key) => (
          <Confirm
            title={t.deleteKeyTitle}
            action={t.deleteTheKey}
            act={() => changeHere('DELETE', `${accountApi(props.account)}/keys/${key.id}`)}
            done={t.keyDeleted}
            onClose={() => setRemoving(undefined)}
          >
            <p>{t.deleteKeyAbout({ key: () => <strong>{key.title}</strong> })}</p>
          </Confirm>
        )}
      </Show>
    </>
  );
}

/** A mistake that is easy to make, and bad: the half that must stay secret. */
const PRIVATE = /-----BEGIN [A-Z ]*PRIVATE KEY-----|^PuTTY-User-Key-File/;

export function AddKey(props: { account: string }) {
  const { busy, at, submit, keep } = createSettingsForm<'key-title' | 'key'>({
    check: ({ key }) => {
      const text = key.trim();
      if (!text) return { at: 'key', text: t.pasteKey };
      if (PRIVATE.test(text))
        return {
          at: 'key',
          text: t.privateKey,
        };
      if (text.split('\n').length > 1) return { at: 'key', text: t.pasteOneKey };
      return undefined;
    },
    send: (values) =>
      changeHere('POST', `${accountApi(props.account)}/keys`, {
        // The end of a key says where it was made. That is a good name for it.
        title: values['key-title'].trim() || nameIn(values.key),
        key: values.key.trim(),
      }),
    adds: true,
    saved: t.keyAdded,
    explain: (error) =>
      [409, 422].includes(error.status)
        ? { at: badText(error) === 'title' ? 'key-title' : 'key', text: error.message }
        : undefined,
  });
  return (
    <form class="form" ref={keep} onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <TextArea
        name="key"
        label={t.publicKey}
        rows={4}
        code
        hint={t.publicKeyHint}
        error={at('key')}
      />
      <TextField name="key-title" label={t.name} hint={t.keyNameHint} error={at('key-title')} />
      <SendButton busy={busy()}>{t.addKey}</SendButton>
    </form>
  );
}

const nameIn = (key: string) => key.trim().split(/\s+/).slice(2).join(' ') || t.keyWithoutName;

const MAKE_KEY = 'ssh-keygen -t ed25519';
const SHOW_KEY = 'cat ~/.ssh/id_ed25519.pub';

/** For who has none yet. */
export function HowToMakeOne() {
  return (
    <details>
      <summary>{t.howToMakeKey}</summary>
      <ol class="steps">
        <li>
          <p>{t.makeKeyFirst}</p>
          <pre class="code sheet" tabindex="0" aria-label={t.command}>
            {MAKE_KEY}
          </pre>
          <p class="muted">{t.passphrase}</p>
        </li>
        <li>
          <p>{t.showPublicHalf}</p>
          <pre class="code sheet" tabindex="0" aria-label={t.command}>
            {SHOW_KEY}
          </pre>
        </li>
      </ol>
      <p class="not-offered">
        <Icon name="lock" />
        <span>{t.privateHalf}</span>
      </p>
    </details>
  );
}
