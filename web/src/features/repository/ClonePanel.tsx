import * as t from '#texts/repository-clone';
import { createSignal, createUniqueId, For, Show } from 'solid-js';
import type { Repo } from '../../api/shapes';
import { remember, remembered } from '../../app/actions';
import { CopyButton } from '../../design/CopyButton';

const COMMAND = 'git clone';
const KEY = 'blood-source.clone-with-ssh';
const [withSsh, setWithSsh] = createSignal(remembered(KEY) !== null);

/** The address for Git, over HTTPS or SSH. The choice is remembered in this browser. */
export function CloneAddress(props: { repo: Repo }) {
  const ways = () => [
    { words: props.repo.clone_http.startsWith('https:') ? 'HTTPS' : 'HTTP', ssh: false },
    ...(props.repo.clone_ssh ? [{ words: 'SSH', ssh: true }] : []),
  ];
  return (
    <div class="clone">
      <Show when={ways().length > 1}>
        <div class="segments" role="group" aria-label={t.cloneWith}>
          <For each={ways()}>
            {(way) => (
              <button
                type="button"
                aria-pressed={withSsh() === way.ssh ? 'true' : 'false'}
                onClick={() => {
                  setWithSsh(way.ssh);
                  remember(KEY, way.ssh ? '1' : null);
                }}
              >
                {way.words}
              </button>
            )}
          </For>
        </div>
      </Show>
      <CloneLine label={t.address} copy={t.copyAddress} text={cloneAddress(props.repo)} />
    </div>
  );
}

function CloneLine(props: { label: string; copy: string; text: string }) {
  const id = createUniqueId();
  const [failed, setFailed] = createSignal<string>();
  let field!: HTMLTextAreaElement;
  return (
    <>
      <label for={id} class="small">
        <strong>{props.label}</strong>
      </label>
      <div class="clone-line">
        <textarea
          id={id}
          ref={(element) => (field = element)}
          class="input mono"
          readonly
          rows={3}
          value={props.text}
          onFocus={() => field.select()}
        />
        <CopyButton
          label={props.copy}
          text={props.text}
          onResult={(copied) => {
            setFailed(copied ? undefined : props.text);
            if (!copied) {
              field.focus();
              field.select();
            }
          }}
        />
      </div>
      <Show when={failed() === props.text}>
        <p role="alert" class="hint">
          {t.manual}
        </p>
      </Show>
    </>
  );
}

/** For repositories that got heavy: everything but the contents of files that nobody opens. */
function PartialClone(props: { repo: Repo }) {
  const command = () => `${COMMAND} --filter=blob:none ${cloneAddress(props.repo)}`;
  return (
    <div class="clone">
      <CloneLine label={t.fasterCommand} copy={t.copyCommand} text={command()} />
      <p class="hint">{t.fasterHint}</p>
    </div>
  );
}

export const cloneAddress = (repo: Repo) =>
  withSsh() && repo.clone_ssh ? repo.clone_ssh : repo.clone_http;

/** What the menu "Clone" opens. */
export default function ClonePanel(props: { repo: Repo }) {
  return (
    <>
      <CloneAddress repo={props.repo} />
      <p class="hint">{t.inTerminal({ command: () => <code>{COMMAND}</code> })}</p>
      <PartialClone repo={props.repo} />
    </>
  );
}
