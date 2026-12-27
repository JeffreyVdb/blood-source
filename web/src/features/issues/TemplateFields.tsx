import { For, Match, Show, Switch } from 'solid-js';
import * as t from '#texts/new-issue';
import type { Repo } from '../../api/shapes';
import type { TemplateField } from '../../api/shapes-issues';
import { Icon } from '../../design/Icon';
import { Rendered } from '../../design/Rendered';
import { MarkdownEditor } from '../discussion/MarkdownEditor';
import { nameOfField } from './answers';

/** The fields of a form that the repository has for new issues. */
export function TemplateFields(props: {
  repo: Repo;
  fields: TemplateField[];
  /** The address can have answers in it, by the id of the field. */
  given: URLSearchParams;
  busy: boolean;
  errorAt: (name: string) => string | undefined;
}) {
  return (
    <For each={props.fields}>
      {(field) => {
        const name = nameOfField(field);
        const label = () => (field.required ? t.required({ label: field.label }) : field.label);
        const value = () => props.given.get(field.id) ?? field.value;
        const error = () => props.errorAt(name);
        return (
          <Switch>
            <Match when={field.kind === 'markdown'}>
              <Rendered html={field.html} />
            </Match>
            <Match
              when={field.kind === 'checkboxes' || (field.kind === 'dropdown' && field.multiple)}
            >
              <fieldset class="choices-field" aria-describedby={`${name}-about ${name}-note`}>
                <legend>{label()}</legend>
                <About field={field} />
                <For each={field.options}>
                  {(option) => (
                    <label class="check">
                      <input
                        type="checkbox"
                        name={name}
                        value={option.label}
                        checked={
                          field.kind === 'dropdown' &&
                          (option.label === field.value ||
                            props.given.getAll(field.id).includes(option.label))
                        }
                      />
                      <Show when={option.html} fallback={<span dir="auto">{option.label}</span>}>
                        {(html) => <Rendered html={html()} />}
                      </Show>
                      <Show when={option.required}>
                        <span class="muted small">{t.isRequired}</span>
                      </Show>
                    </label>
                  )}
                </For>
                <Mistake name={name} text={error()} />
              </fieldset>
            </Match>
            <Match when={field.kind === 'textarea' && field.code === null}>
              <About field={field} />
              <MarkdownEditor
                repo={props.repo}
                name={name}
                label={label()}
                value={value()}
                placeholder={field.placeholder}
                small
                busy={props.busy}
                error={error()}
              />
            </Match>
            <Match when={true}>
              <div class="field">
                <label for={name} dir="auto">
                  {label()}
                </label>
                <About field={field} />
                <Switch>
                  <Match when={field.kind === 'dropdown'}>
                    <select
                      class="input"
                      id={name}
                      name={name}
                      aria-invalid={error() ? 'true' : undefined}
                      aria-describedby={`${name}-about ${name}-note`}
                    >
                      <option value="">{t.nothingChosen}</option>
                      <For each={field.options}>
                        {(option) => (
                          <option value={option.label} selected={option.label === value()}>
                            {option.label}
                          </option>
                        )}
                      </For>
                    </select>
                  </Match>
                  <Match when={field.kind === 'textarea'}>
                    <textarea
                      class="input mono"
                      id={name}
                      name={name}
                      rows={6}
                      spellcheck="false"
                      placeholder={field.placeholder}
                      defaultValue={value()}
                      aria-invalid={error() ? 'true' : undefined}
                      aria-describedby={`${name}-about ${name}-note`}
                    />
                  </Match>
                  <Match when={true}>
                    <input
                      class="input"
                      id={name}
                      name={name}
                      type="text"
                      inputmode={field.number ? 'decimal' : undefined}
                      dir="auto"
                      autocomplete="off"
                      placeholder={field.placeholder}
                      defaultValue={value()}
                      aria-invalid={error() ? 'true' : undefined}
                      aria-describedby={`${name}-about ${name}-note`}
                    />
                  </Match>
                </Switch>
                <Mistake name={name} text={error()} />
              </div>
            </Match>
          </Switch>
        );
      }}
    </For>
  );
}

/** What the file says about a question. */
function About(props: { field: TemplateField }) {
  return (
    <div class="field-about muted small" id={`${nameOfField(props.field)}-about`}>
      <Show when={props.field.html}>{(html) => <Rendered html={html()} />}</Show>
    </div>
  );
}

function Mistake(props: { name: string; text?: string }) {
  return (
    <div class="note" id={`${props.name}-note`} role="alert">
      <Show when={props.text}>
        <p class="error">
          <Icon name="issue" />
          {props.text}
        </p>
      </Show>
    </div>
  );
}
