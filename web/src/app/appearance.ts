import { createSignal } from 'solid-js';
import { remember, remembered } from './actions';

const THEME = 'blood-source.theme';
const WIDTH = 'blood-source.width';
export type Theme = 'system' | 'light' | 'dark';
export type Width = 'standard' | 'wide';

const [theme, setTheme] = createSignal<Theme>('system');
const [width, setWidth] = createSignal<Width>('standard');
export { theme, width };

function applyTheme(value: Theme) {
  setTheme(value);
  document.documentElement.dataset.theme = value;
}

function applyWidth(value: Width) {
  setWidth(value);
  document.documentElement.dataset.width = value;
}

export function chooseTheme(value: Theme) {
  applyTheme(value);
  remember(THEME, value === 'system' ? null : value);
}

export function chooseWidth(value: Width) {
  applyWidth(value);
  remember(WIDTH, value === 'standard' ? null : value);
}

/** Apply before rendering the first page. CSS follows the device while System is selected. */
export function loadAppearance() {
  const saved = remembered(THEME);
  applyTheme(saved === 'light' || saved === 'dark' ? saved : 'system');
  applyWidth(remembered(WIDTH) === 'wide' ? 'wide' : 'standard');
}
