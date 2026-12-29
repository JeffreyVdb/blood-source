import { For } from 'solid-js';
import * as t from '#texts/appearance';
import {
  chooseTheme,
  chooseWidth,
  theme,
  width,
  type Theme,
  type Width,
} from '../../app/appearance';
import './appearance.css';

const themes: Record<Theme, string> = { system: t.system, light: t.light, dark: t.dark };
const widths: Record<Width, string> = { standard: t.standard, wide: t.wide };

export default function Appearance() {
  return (
    <div class="appearance">
      <p class="muted">{t.about}</p>
      <Options
        name="theme"
        label={t.theme}
        hint={t.follows}
        options={themes}
        value={theme()}
        choose={chooseTheme}
      />
      <Options
        name="width"
        label={t.width}
        hint={t.widthHint}
        options={widths}
        value={width()}
        choose={chooseWidth}
      />
    </div>
  );
}

function Options<T extends string>(props: {
  name: string;
  label: string;
  hint: string;
  options: Record<T, string>;
  value: T;
  choose: (value: T) => void;
}) {
  return (
    <fieldset class="choices-field">
      <legend class="title">{props.label}</legend>
      <div class="appearance-options">
        <For each={Object.keys(props.options) as T[]}>
          {(value) => (
            <label>
              <span class="sample on-serum" data-sample={value} aria-hidden="true">
                <span />
              </span>
              <span class="check">
                <input
                  type="radio"
                  name={props.name}
                  value={value}
                  checked={props.value === value}
                  onChange={() => props.choose(value)}
                />
                <span>{props.options[value]}</span>
              </span>
            </label>
          )}
        </For>
      </div>
      <p class="hint">{props.hint}</p>
    </fieldset>
  );
}
