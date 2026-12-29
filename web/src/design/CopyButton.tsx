import { createSignal, onCleanup } from 'solid-js';
import * as t from '#texts/copy';
import { copyText } from './copy';
import { Icon } from './Icon';

const SAID_MS = 2000;

/** Copies something, and says whether that worked. `label` says what: 'Copy the address'. */
export function CopyButton(props: { text: string; label: string; class?: string }) {
  const [said, setSaid] = createSignal<'copied' | 'notCopied'>();
  let timer: ReturnType<typeof setTimeout> | undefined;
  onCleanup(() => clearTimeout(timer));
  const copy = async () => {
    setSaid((await copyText(props.text)) ? 'copied' : 'notCopied');
    clearTimeout(timer);
    timer = setTimeout(() => setSaid(undefined), SAID_MS);
  };
  return (
    <button
      class={['icon-button', props.class]}
      type="button"
      data-state={said()}
      aria-label={props.label}
      title={props.label}
      onClick={copy}
    >
      <Icon name={said() === 'copied' ? 'check' : said() ? 'close' : 'copy'} />
      <span class="sr" role="status">
        {said() === 'copied' ? t.copied : said() ? t.notCopied : ''}
      </span>
    </button>
  );
}
