import { createSignal, For, Show } from 'solid-js';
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
                    Added <Time at={key().created_at} />
                    <Show when={key().last_used_at} fallback=", never used">
                      {(at) => (
                        <>
                          , last used <Time at={at()} />
                        </>
                      )}
                    </Show>
                  </span>
                </div>
                <ActButton
                  label={`Delete the key ${key().title}`}
                  onClick={() => setRemoving(key())}
                >
                  Delete
                </ActButton>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <Show when={removing()} keyed>
        {(key) => (
          <Confirm
            title="Delete this key?"
            action="Delete the key"
            act={() => changeHere('DELETE', `${accountApi(props.account)}/keys/${key.id}`)}
            done="The key is deleted."
            onClose={() => setRemoving(undefined)}
          >
            <p>
              Whoever uses <strong>{key.title}</strong> can no longer reach this server with it. You
              can add the same key again.
            </p>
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
      if (!text) return { at: 'key', text: 'Paste a public key.' };
      if (PRIVATE.test(text))
        return {
          at: 'key',
          text: 'This is the private key, which nobody else may have. Nothing was sent. Paste the content of the file that ends in .pub.',
        };
      if (text.split('\n').length > 1) return { at: 'key', text: 'Paste one key, in one line.' };
      return undefined;
    },
    send: (values) =>
      changeHere('POST', `${accountApi(props.account)}/keys`, {
        // The end of a key says where it was made. That is a good name for it.
        title: values['key-title'].trim() || nameIn(values.key),
        key: values.key.trim(),
      }),
    adds: true,
    saved: 'The key is added.',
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
        label="Public key"
        rows={4}
        code
        hint="It begins with ssh-ed25519, ssh-rsa or ecdsa-sha2, or with sk- for a security key."
        error={at('key')}
      />
      <TextField
        name="key-title"
        label="Name"
        hint="Which device it is on. Left empty, it is what stands at the end of the key."
        error={at('key-title')}
      />
      <SendButton busy={busy()}>Add the key</SendButton>
    </form>
  );
}

const nameIn = (key: string) => key.trim().split(/\s+/).slice(2).join(' ') || 'Key';

/** For who has none yet. */
export function HowToMakeOne() {
  return (
    <details>
      <summary>How to make a key</summary>
      <ol class="steps">
        <li>
          <p>In a terminal, on the device where you use Git:</p>
          <pre class="code sheet" tabindex="0" aria-label="Command">
            ssh-keygen -t ed25519
          </pre>
          <p class="muted">Choose a passphrase. It protects the key if somebody gets the file.</p>
        </li>
        <li>
          <p>Show the public half, and paste it here:</p>
          <pre class="code sheet" tabindex="0" aria-label="Command">
            cat ~/.ssh/id_ed25519.pub
          </pre>
        </li>
      </ol>
      <p class="not-offered">
        <Icon name="lock" />
        <span>The file without .pub is the private half. Never paste or send that one.</span>
      </p>
    </details>
  );
}
