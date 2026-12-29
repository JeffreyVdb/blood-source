import { createUniqueId, For, Show } from 'solid-js';
import * as t from '#texts/runners';
import { Icon } from '../../design/Icon';
import type {
  ErrorKey,
  FieldKey,
  ResourceMode,
  SetupErrors,
  SetupMode,
  SetupValues,
} from './command';

const ERROR_TEXT: Record<ErrorKey, string> = {
  memoryBad: t.memoryBad,
  cpusBad: t.cpusBad,
  jobsBad: t.jobsBad,
  dataDirBad: t.dataDirBad,
  diskBad: t.diskBad,
  setupNameBad: t.setupNameBad,
  refuseNetworksBad: t.refuseNetworksBad,
  caFileBad: t.caFileBad,
};

const errorText = (key?: ErrorKey) => (key ? ERROR_TEXT[key] : undefined);

/** Shared controlled options for generating a `blood-source runner setup` command. */
export function SetupOptions(props: {
  mode: SetupMode;
  values: SetupValues;
  errors: SetupErrors;
  onChange: (next: SetupValues) => void;
  advancedOpen?: boolean;
  onAdvancedToggle?: (open: boolean) => void;
  refRoot?: (element: HTMLDivElement) => void;
}) {
  const prefix = createUniqueId();
  const patch = (change: Partial<SetupValues>) => props.onChange({ ...props.values, ...change });
  const idOf = (field: string) => `${prefix}-${field}`;

  const resourceChoices = (): { value: ResourceMode; words: string; hint: string }[] => [
    props.mode === 'add'
      ? { value: 'default', words: t.resourcesDefault, hint: t.resourcesDefaultHint }
      : { value: 'keep', words: t.resourcesKeep, hint: t.resourcesKeepHint },
    { value: 'all', words: t.resourcesAll, hint: t.resourcesAllHint },
    { value: 'custom', words: t.resourcesCustom, hint: t.resourcesCustomHint },
  ];

  return (
    <div class="runner-setup" ref={(element) => props.refRoot?.(element)}>
      <fieldset class="choices-field">
        <legend>{t.resources}</legend>
        <For each={resourceChoices()}>
          {(option) => (
            <label class="choice">
              <input
                type="radio"
                name={idOf('resources')}
                value={option.value}
                checked={props.values.resources === option.value}
                onChange={() => patch({ resources: option.value })}
              />
              <span>
                <strong>{option.words}</strong>
                <span class="hint">{option.hint}</span>
              </span>
            </label>
          )}
        </For>
      </fieldset>

      <Show when={props.values.resources === 'custom'}>
        <div class="runner-pair">
          <ControlledField
            id={idOf('memory')}
            field="memory"
            label={t.memory}
            placeholder={t.memoryPlaceholder}
            hint={t.memoryHint}
            error={errorText(props.errors.memory)}
            value={props.values.memory}
            onInput={(memory) => patch({ memory })}
            exact
          />
          <ControlledField
            id={idOf('cpus')}
            field="cpus"
            label={t.cpus}
            placeholder={t.cpusPlaceholder}
            hint={t.cpusHint}
            error={errorText(props.errors.cpus)}
            value={props.values.cpus}
            onInput={(cpus) => patch({ cpus })}
            exact
          />
        </div>
      </Show>

      <ControlledField
        id={idOf('jobs')}
        field="jobs"
        class="runner-jobs"
        label={t.jobs}
        placeholder={t.jobsPlaceholder}
        hint={props.mode === 'edit' ? t.jobsHintEdit : t.jobsHint}
        error={errorText(props.errors.jobs)}
        value={props.values.jobs}
        onInput={(jobs) => patch({ jobs })}
        inputmode="numeric"
        exact
      />

      <details
        class="more runner-advanced"
        open={props.advancedOpen}
        onToggle={(event) => props.onAdvancedToggle?.(event.currentTarget.open)}
      >
        <summary>{t.advanced}</summary>
        <div class="runner-advanced-body">
          <Show when={props.mode === 'add'}>
            <ControlledField
              id={idOf('dataDir')}
              field="dataDir"
              label={t.dataDir}
              placeholder={t.dataDirPlaceholder}
              hint={t.dataDirHint}
              error={errorText(props.errors.dataDir)}
              value={props.values.dataDir}
              onInput={(dataDir) => patch({ dataDir })}
              exact
              mono
            />
            <ControlledField
              id={idOf('disk')}
              field="disk"
              label={t.disk}
              placeholder={t.diskPlaceholder}
              hint={t.diskHint}
              error={errorText(props.errors.disk)}
              value={props.values.disk}
              onInput={(disk) => patch({ disk })}
              exact
            />
            <ControlledField
              id={idOf('name')}
              field="name"
              label={t.setupName}
              hint={t.setupNameHint}
              error={errorText(props.errors.name)}
              value={props.values.name}
              onInput={(name) => patch({ name })}
            />
          </Show>

          <div class="field">
            <label for={idOf('refuse')}>{t.refuseNetworks}</label>
            <textarea
              class="input mono runner-ltr"
              id={idOf('refuse')}
              data-setup-field="refuse"
              rows={2}
              dir="ltr"
              placeholder={t.refuseNetworksPlaceholder}
              value={props.values.refuse}
              autocomplete="off"
              autocapitalize="none"
              spellcheck="false"
              aria-invalid={props.errors.refuse ? 'true' : undefined}
              aria-describedby={idOf('refuse-note')}
              onInput={(event) => patch({ refuse: event.currentTarget.value })}
            />
            <FieldNote
              id={idOf('refuse-note')}
              hint={props.mode === 'edit' ? t.refuseNetworksHintEdit : t.refuseNetworksHint}
              error={errorText(props.errors.refuse)}
            />
          </div>

          <ControlledField
            id={idOf('caFile')}
            field="caFile"
            label={t.caFile}
            placeholder={t.caFilePlaceholder}
            hint={t.caFileHint}
            error={errorText(props.errors.caFile)}
            value={props.values.caFile}
            onInput={(caFile) => patch({ caFile })}
            exact
            mono
          />

          <label class="choice">
            <input
              type="checkbox"
              checked={props.values.yes}
              onChange={(event) => patch({ yes: event.currentTarget.checked })}
            />
            <span>
              <strong>{t.yes}</strong>
              <span class="hint">{t.yesHint}</span>
            </span>
          </label>

          <Show when={props.mode === 'edit'}>
            <p class="muted runner-note">{t.diskCannotChange}</p>
          </Show>
        </div>
      </details>
    </div>
  );
}

function ControlledField(props: {
  id: string;
  field: FieldKey;
  class?: string;
  label: string;
  placeholder?: string;
  hint: string;
  error?: string;
  value: string;
  onInput: (value: string) => void;
  exact?: boolean;
  mono?: boolean;
  inputmode?: 'numeric';
}) {
  return (
    <div class={['field', props.class]}>
      <label for={props.id}>{props.label}</label>
      <input
        class={['input', { mono: props.mono, 'runner-ltr': props.exact }]}
        id={props.id}
        data-setup-field={props.field}
        type="text"
        inputmode={props.inputmode}
        placeholder={props.placeholder}
        value={props.value}
        autocomplete="off"
        dir={props.exact ? 'ltr' : 'auto'}
        autocapitalize={props.exact ? 'none' : undefined}
        spellcheck={props.exact ? 'false' : undefined}
        aria-invalid={props.error ? 'true' : undefined}
        aria-describedby={`${props.id}-note`}
        onInput={(event) => props.onInput(event.currentTarget.value)}
      />
      <FieldNote id={`${props.id}-note`} hint={props.hint} error={props.error} />
    </div>
  );
}

function FieldNote(props: { id: string; hint: string; error?: string }) {
  return (
    <div class="note" id={props.id} role="alert">
      <Show when={props.error} fallback={<p class="hint">{props.hint}</p>}>
        <p class="error">
          <Icon name="issue" />
          {props.error}
        </p>
      </Show>
    </div>
  );
}
