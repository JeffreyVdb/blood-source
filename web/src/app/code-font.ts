import { remember, remembered } from './actions';

const KEY = 'blood-source.code-font';
export type CodeFont = 'ubuntu' | 'commit' | 'system';

export function loadCodeFont() {
  const saved = remembered(KEY);
  document.documentElement.dataset.mono =
    saved === 'commit' || saved === 'system' ? saved : 'ubuntu';
}

export function chooseCodeFont(font: CodeFont) {
  document.documentElement.dataset.mono = font;
  remember(KEY, font === 'ubuntu' ? null : font);
}
