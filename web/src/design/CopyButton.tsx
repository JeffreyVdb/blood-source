import { createSignal, onCleanup } from 'solid-js';
import { copyText } from './copy';
import { Icon } from './Icon';

const SAID_MS = 2000;

/** Copies something, and says whether that worked. `label` says what: 'Copy the address'. */
export function CopyButton(props: { text: string; label: string }) {
  const [said, setSaid] = createSignal<'' | 'Copied' | 'Not copied'>('');
  let timer: ReturnType<typeof setTimeout> | undefined;
  onCleanup(() => clearTimeout(timer));
  const copy = async () => {
    setSaid((await copyText(props.text)) ? 'Copied' : 'Not copied');
    clearTimeout(timer);
    timer = setTimeout(() => setSaid(''), SAID_MS);
  };
  return (
    <button
      class="icon-button"
      type="button"
      aria-label={props.label}
      title={props.label}
      onClick={copy}
    >
      <Icon name={said() === 'Copied' ? 'check' : said() ? 'close' : 'copy'} />
      <span class="sr" role="status">
        {said()}
      </span>
    </button>
  );
}
