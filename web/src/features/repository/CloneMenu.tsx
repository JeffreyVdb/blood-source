import { createSignal, For, Show } from 'solid-js';
import type { Repo } from '../../api/shapes';
import { remember, remembered } from '../../app/actions';
import { CopyButton } from '../../design/CopyButton';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';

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
        <div class="segments" role="group" aria-label="Clone with">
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
          aria-label="Address to clone"
          value={cloneAddress(props.repo)}
          onFocus={(event) => event.currentTarget.select()}
        />
        <CopyButton label="Copy the address" text={cloneAddress(props.repo)} />
      </div>
    </div>
  );
}

/** For repositories that got heavy: everything but the contents of files that nobody opens. */
function PartialClone(props: { repo: Repo }) {
  const command = () => `git clone --filter=blob:none ${cloneAddress(props.repo)}`;
  return (
    <div class="clone">
      <p>
        <strong>Clone faster</strong>
      </p>
      <div class="clone-line">
        <input
          class="input mono"
          readonly
          aria-label="Command for a faster clone"
          value={command()}
          onFocus={(event) => event.currentTarget.select()}
        />
        <CopyButton label="Copy the command" text={command()} />
      </div>
      <p class="hint">
        Helps with a long history or many images. Git fetches the files of old versions when you
        need them, so you need a connection then.
      </p>
    </div>
  );
}

export const cloneAddress = (repo: Repo) =>
  withSsh() && repo.clone_ssh ? repo.clone_ssh : repo.clone_http;

export function CloneMenu(props: { repo: Repo }) {
  return (
    <Menu
      class="button"
      kind="panel"
      align="end"
      button={
        <>
          Clone
          <Icon name="down" />
        </>
      }
    >
      <CloneAddress repo={props.repo} />
      <p class="hint">
        In a terminal: <code>git clone</code> and this address.
      </p>
      <PartialClone repo={props.repo} />
    </Menu>
  );
}
