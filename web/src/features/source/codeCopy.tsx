import { render } from '@solidjs/web';
import * as t from '#texts/source';
import { CopyButton } from '../../design/CopyButton';

/** Gives each highlighted code block a button to copy its text. */
export function addCopyButtons(box: HTMLElement): () => void {
  const stops: (() => void)[] = [];
  for (const pre of box.querySelectorAll('pre.code')) {
    if (pre.parentElement?.classList.contains('code-block')) continue;
    const wrap = document.createElement('div');
    wrap.className = 'code-block';
    pre.replaceWith(wrap);
    wrap.append(pre);
    const text = (pre.querySelector('code') ?? pre).textContent ?? '';
    stops.push(render(() => <CopyButton class="code-copy" text={text} label={t.copyCode} />, wrap));
  }
  return () => {
    for (const stop of stops) stop();
  };
}
