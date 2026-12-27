import type { JSX } from '@solidjs/web';
import { createSignal, For, Show } from 'solid-js';
import * as fields from '#texts/fields';
import * as settings from '#texts/settings';
import * as t from '#texts/labels';
import { badText } from '../../api/client';
import { change } from '../../api/page';
import type { LabelCount, LabelLine } from '../../api/shapes-issues';
import { createForm } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { FormError, SendButton, TextArea, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { toast } from '../../design/toast';
import { forgetChoices } from '../discussion/api';
import { LabelChip } from '../discussion/LabelChip';
import { WritingIcon } from '../discussion/WritingIcon';
import { Confirm } from '../settings/parts';
import './issues.css';

/** Labels below each other, with what can be done with them. For repositories and organisations. */
export function LabelList(props: {
  labels: LabelCount[];
  may: boolean;
  /** Where they are changed: `/api/v1/repos/ada/engine/labels`. */
  api: string;
  /** Pages that show them: see `change`. */
  forget: string[];
  /** The list of the issues that have a label. An organisation has none. */
  toIssues?: (label: LabelLine) => string;
  label: string;
}) {
  const [open, setOpen] = createSignal<{ what: 'change' | 'delete'; label: LabelLine }>();
  const close = () => setOpen(undefined);
  const asked = (what: 'change' | 'delete') => {
    const now = open();
    return now?.what === what ? now.label : undefined;
  };
  const remove = async ({ id }: LabelLine) => {
    await change('DELETE', `${props.api}/${id}`, undefined, { forget: props.forget });
    forgetChoices();
  };
  return (
    <>
      <ul class="rows sheet label-rows" aria-label={props.label}>
        <For each={props.labels} keyed={({ label }) => label.id}>
          {(one) => (
            <li>
              <span class="label-name">
                <LabelChip label={{ ...one().label, description: '' }} />
                <Show when={one().label.exclusive}>
                  <span class="label">{t.exclusive}</span>
                </Show>
                <Show when={one().label.archived}>
                  <span class="label">{t.archived}</span>
                </Show>
              </span>
              <span class="label-about" dir="auto">
                {one().label.description}
              </span>
              <span class="label-count num">
                <Show
                  when={one().open > 0 && props.toIssues}
                  fallback={<span class="muted">{t.openIssues({ count: one().open })}</span>}
                >
                  <a href={props.toIssues!(one().label)}>{t.openIssues({ count: one().open })}</a>
                </Show>
              </span>
              <Show when={props.may}>
                <Menu
                  align="end"
                  class="icon-button"
                  label={t.moreFor({ label: one().label.name })}
                  button={<Icon name="more" />}
                >
                  {(shut) => {
                    const ask = (what: 'change' | 'delete') => () => {
                      shut();
                      setOpen({ what, label: one().label });
                    };
                    return (
                      <>
                        <button type="button" onClick={ask('change')}>
                          <WritingIcon name="pencil" />
                          {t.change}
                        </button>
                        <button type="button" onClick={ask('delete')}>
                          <Icon name="bin" />
                          {t.deleteLabel}
                        </button>
                      </>
                    );
                  }}
                </Menu>
              </Show>
            </li>
          )}
        </For>
      </ul>
      <Show when={asked('change')} keyed>
        {(label) => (
          <EditLabel label={label} api={props.api} forget={props.forget} onClose={close} />
        )}
      </Show>
      <Show when={asked('delete')} keyed>
        {(label) => (
          <Confirm
            title={t.deleteTitle({ label: label.name })}
            action={t.deleteLabel}
            done={t.deleted({ label: label.name })}
            act={() => remove(label)}
            onClose={close}
          >
            <p>{t.deleteAbout}</p>
            <p>{t.archiveInstead}</p>
          </Confirm>
        )}
      </Show>
    </>
  );
}

/** Colours to begin with. They are as different as eight can be, also for the colour-blind. */
const COLORS = ['cf0f27', 'e8740c', 'ffc24d', '1f6f63', '17568c', '6f3f98', 'c2708a', '6b6b6b'];
type Field = 'label-name' | 'label-color' | 'label-about' | 'exclusive' | 'archived';

/** A new label, or changes of one that is there. */
export function EditLabel(props: {
  label?: LabelLine;
  api: string;
  forget: string[];
  onClose: () => void;
}) {
  const label = () => props.label;
  const [color, setColor] = createSignal(() => props.label?.color ?? COLORS[0]!);
  const [name, setName] = createSignal(() => props.label?.name ?? '');
  const plain = (text: string) => text.trim().replace(/^#/, '').toLowerCase();
  const { busy, at, submit } = createForm<Field>({
    check: (values) => {
      if (!values['label-name'].trim()) return { at: 'label-name', text: t.enterName };
      if (!/^[0-9a-f]{6}$/.test(plain(values['label-color'])))
        return { at: 'label-color', text: t.enterColor };
      if (values.exclusive && !/^.*[^/ ].*\/.+$/.test(values['label-name'].trim()))
        return { at: 'label-name', text: t.needsScope };
      return undefined;
    },
    send: async (values) => {
      const { label, api, forget, onClose } = { ...props };
      const name = values['label-name'].trim();
      await change(
        label ? 'PATCH' : 'POST',
        label ? `${api}/${label.id}` : api,
        {
          name,
          color: `#${plain(values['label-color'])}`,
          description: values['label-about'].trim(),
          exclusive: values.exclusive === 'on',
          is_archived: values.archived === 'on',
        },
        { forget },
      );
      forgetChoices();
      onClose();
      toast(label ? t.saved({ label: name }) : t.created({ label: name }));
    },
    explain: (error) => {
      if (![409, 422].includes(error.status)) return undefined;
      const field = badText(error) === 'description' ? 'label-about' : 'label-name';
      return { at: field, text: error.message };
    },
  });
  return (
    <Dialog title={label() ? t.changeTitle : t.newLabel} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <p class="label-preview" aria-hidden="true">
          <LabelChip label={{ name: name().trim() || t.name, color: plain(color()) }} />
        </p>
        <div onInput={(event) => setName((event.target as HTMLInputElement).value)}>
          <TextField
            name="label-name"
            label={t.name}
            value={label()?.name}
            error={at('label-name')}
          />
        </div>
        <ColorField color={color()} onColor={setColor} error={at('label-color')} />
        <TextArea
          name="label-about"
          label={fields.description}
          hint={t.descriptionHint}
          rows={2}
          value={label()?.description}
          error={at('label-about')}
        />
        <Check
          name="exclusive"
          checked={label()?.exclusive}
          words={t.exclusive}
          hint={t.exclusiveAbout}
        />
        <Show when={label()}>
          <Check
            name="archived"
            checked={label()?.archived}
            words={t.archived}
            hint={t.archivedAbout}
          />
        </Show>
        <div class="choices">
          <SendButton busy={busy()}>{label() ? settings.save : t.create}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function Check(props: { name: string; checked?: boolean; words: string; hint: JSX.Element }) {
  return (
    <label class="choice">
      <input type="checkbox" name={props.name} checked={props.checked} />
      <span>
        <strong>{props.words}</strong>
        <span class="hint">{props.hint}</span>
      </span>
    </label>
  );
}

/** A colour by its number, from the window of the browser, or one of a few. */
function ColorField(props: { color: string; onColor: (color: string) => void; error?: string }) {
  const valid = () => {
    const color = props.color.trim().replace(/^#/, '');
    return /^[0-9a-f]{6}$/i.test(color) ? `#${color}` : '#000000';
  };
  let field!: HTMLInputElement;
  const take = (color: string) => {
    field.value = color.replace(/^#/, '');
    props.onColor(field.value);
  };
  return (
    <div class="field">
      <label for="label-color">{t.color}</label>
      <div class="color-field">
        <input
          type="color"
          aria-label={t.pickColor}
          value={valid()}
          onInput={(event) => take(event.currentTarget.value)}
        />
        <input
          ref={(element) => (field = element)}
          class="input mono"
          id="label-color"
          name="label-color"
          autocomplete="off"
          autocapitalize="none"
          spellcheck="false"
          maxlength={7}
          defaultValue={props.color}
          aria-invalid={props.error ? 'true' : undefined}
          aria-describedby="label-color-note"
          onInput={(event) => props.onColor(event.currentTarget.value)}
        />
      </div>
      <div class="color-choices" role="group" aria-label={t.someColors}>
        <For each={COLORS}>
          {(color, place) => (
            <button
              type="button"
              aria-label={t.colorNumber({ number: place() + 1, color })}
              aria-pressed={valid().slice(1).toLowerCase() === color ? 'true' : 'false'}
              ref={(element) => element.style.setProperty('background-color', `#${color}`)}
              onClick={() => take(color)}
            />
          )}
        </For>
      </div>
      <div class="note" id="label-color-note" role="alert">
        <Show when={props.error} fallback={<p class="hint">{t.colorHint}</p>}>
          <p class="error">
            <Icon name="issue" />
            {props.error}
          </p>
        </Show>
      </div>
    </div>
  );
}
