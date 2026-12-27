import * as t from '#texts/repository-clone';
import { createSignal, For, Show } from 'solid-js';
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
      <div class="clone-line">
        <input
          class="input mono"
          readonly
          aria-label={t.address}
          value={cloneAddress(props.repo)}
          onFocus={(event) => event.currentTarget.select()}
        />
        <CopyButton label={t.copyAddress} text={cloneAddress(props.repo)} />
      </div>
    </div>
  );
}

/** For repositories that got heavy: everything but the contents of files that nobody opens. */
function PartialClone(props: { repo: Repo }) {
  const command = () => `${COMMAND} --filter=blob:none ${cloneAddress(props.repo)}`;
  return (
    <div class="clone">
      <p>
        <strong>{t.faster}</strong>
      </p>
      <div class="clone-line">
        <input
          class="input mono"
          readonly
          aria-label={t.fasterCommand}
          value={command()}
          onFocus={(event) => event.currentTarget.select()}
        />
        <CopyButton label={t.copyCommand} text={command()} />
      </div>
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
