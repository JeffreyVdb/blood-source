import { For } from 'solid-js';
import * as t from '#texts/common';
import { Dialog } from '../design/Dialog';
import { chooseCodeFont, type CodeFont } from './code-font';

const fonts: Record<CodeFont, string> = {
  ubuntu: 'Ubuntu Sans Mono',
  commit: 'Commit Mono',
  system: t.systemMono,
};

export default function CodeFontDialog(props: { onClose: () => void }) {
  return (
    <Dialog title={t.codeFont} onClose={props.onClose}>
      <div class="font-choices">
        <For each={Object.keys(fonts) as CodeFont[]}>
          {(font) => (
            <label class="check" data-mono={font}>
              <input
                type="radio"
                name="font"
                checked={document.documentElement.dataset.mono === font}
                onChange={() => chooseCodeFont(font)}
              />
              <span>{fonts[font]}</span>
            </label>
          )}
        </For>
      </div>
      <p class="muted small">{t.fontAbout}</p>
    </Dialog>
  );
}
