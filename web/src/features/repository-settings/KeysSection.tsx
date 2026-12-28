import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/deploy-keys';
import { badText } from '../../api/client';
import { change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { DeployKey, DeployKeysData } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { FormError, SendButton, TextArea, TextField } from '../../design/Field';
import { Time } from '../../design/Time';
import { createAct } from '../settings/act';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, NotOffered, Part } from '../settings/parts';
import { badPublicKey } from '../settings/words';
import { repoApi } from './api';
import { Tick } from './Tick';

/** SSH keys that open this repository and belong to no account. */
export default function KeysSection(props: { data: DeployKeysData }) {
  const { run, busy, error } = createAct();
  const [deleting, setDeleting] = createSignal<DeployKey>();
  const repo = () => props.data.repo;
  const at = () => `${repoApi(repo())}/keys`;
  const turn = (key: DeployKey) => {
    const to = `/api/blood-source/v1/repos${repoAddress(repo())}/keys/${key.id}`;
    const wish = { is_active: !key.is_active };
    void run(
      `${key.id}`,
      () => change('PATCH', to, wish, { forget: [''] }),
      wish.is_active ? t.isOn : t.isOff,
    );
  };

  return (
    <>
      <Part title={t.title} about={t.about}>
        <Show when={repo().archived}>
          <NotOffered>{t.archived}</NotOffered>
        </Show>
        <FormError text={error()} />
        <Show when={props.data.keys.length > 0} fallback={<p class="muted">{t.none}</p>}>
          <ul class="sheet rows things">
            <For each={props.data.keys} keyed={(key) => key.id}>
              {(key) => (
                <li>
                  <div class="thing">
                    <span class="thing-name">
                      <bdi>{key().title}</bdi>{' '}
                      <span class="label">{key().can_write ? t.writes : t.reads}</span>{' '}
                      <Show when={!key().is_active}>
                        <span class="label">{t.off}</span>
                      </Show>
                    </span>
                    <code>
                      {key().kind} {key().fingerprint}
                    </code>
                    <Show when={key().off_because === 'maker'}>
                      <span>{t.offMaker}</span>
                    </Show>
                    <span class="muted">
                      <Added of={key()} />
                      {' · '}
                      <Show when={key().last_used_at} fallback={t.neverUsed}>
                        {(at) => t.used({ time: () => <Time at={at()} /> })}
                      </Show>
                    </span>
                  </div>
                  <div class="thing-ends">
                    {/* A key can always be closed, but opened only while the repository can be changed. */}
                    <Show when={key().is_active || !repo().archived}>
                      <ActButton
                        busy={busy(`${key().id}`)}
                        label={(key().is_active ? t.switchOffKey : t.switchOnKey)({
                          name: key().title,
                        })}
                        onClick={() => turn(key())}
                      >
                        {key().is_active ? t.switchOff : t.switchOn}
                      </ActButton>
                    </Show>
                    <ActButton
                      label={t.deleteKey({ name: key().title })}
                      onClick={() => setDeleting(key())}
                    >
                      {t.deleteOne}
                    </ActButton>
                  </div>
                </li>
              )}
            </For>
          </ul>
        </Show>
      </Part>
      <Show when={!repo().archived}>
        <Part title={t.addTitle}>
          <AddKey repo={repo()} at={at()} />
          <HowTo repo={repo()} />
        </Part>
      </Show>
      <Show when={deleting()} keyed>
        {(key) => (
          <Confirm
            title={t.deleteTitle}
            action={t.deleteIt}
            done={t.deleted}
            act={() => change('DELETE', `${at()}/${key.id}`, undefined, { forget: [''] })}
            onClose={() => setDeleting(undefined)}
          >
            <p>{t.deleteAbout({ key: () => <strong>{key.title}</strong> })}</p>
          </Confirm>
        )}
      </Show>
    </>
  );
}

function Added(props: { of: DeployKey }) {
  const time = () => <Time at={props.of.created_at} />;
  return (
    <Show when={props.of.maker} fallback={t.added({ time })}>
      {(name) => t.addedBy({ time, name: name() })}
    </Show>
  );
}

function AddKey(props: { repo: Repo; at: string }) {
  const { busy, at, submit, keep } = createSettingsForm<'key-title' | 'key' | 'writes'>({
    check: ({ key }) => {
      const bad = badPublicKey(key, t.pasteKey);
      return bad ? { at: 'key', text: bad } : undefined;
    },
    send: (values) =>
      change(
        'POST',
        props.at,
        {
          title: values['key-title'].trim(),
          key: values.key.trim(),
          read_only: values.writes !== 'on',
        },
        { forget: [''] },
      ),
    adds: true,
    saved: t.isAdded,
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
      <TextField name="key-title" label={t.name} hint={t.nameHint} error={at('key-title')} />
      <Tick name="writes" on={false} words={t.mayWrite} hint={t.mayWriteHint} />
      <SendButton busy={busy()}>{t.add}</SendButton>
    </form>
  );
}

/** For a machine: a key without a passphrase in a file of its own. */
function HowTo(props: { repo: Repo }) {
  const file = () => `~/.ssh/deploy-${props.repo.name}`;
  const steps = () => [
    [t.makeIt, `ssh-keygen -t ed25519 -N "" -f ${file()}`],
    [t.showIt, `cat ${file()}.pub`],
    [
      t.useIt,
      `GIT_SSH_COMMAND="ssh -i ${file()} -o IdentitiesOnly=yes" git clone ${props.repo.clone_ssh}`,
    ],
  ];
  return (
    <details>
      <summary>{t.howTo}</summary>
      <ol class="steps">
        <For each={steps()}>
          {(step) => (
            <li>
              <p>{step[0]}</p>
              <pre class="code sheet" tabindex="0" aria-label={t.command}>
                {step[1]}
              </pre>
            </li>
          )}
        </For>
      </ol>
    </details>
  );
}
