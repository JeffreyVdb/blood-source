import { createSignal, For, Show, untrack } from 'solid-js';
import * as t from '#texts/secrets';
import * as fields from '#texts/fields';
import { change } from '../../api/page';
import type { SecretsData, Shelf } from '../../api/shapes-actions';
import { createForm } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { FormError, NameField, SendButton, TextArea, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { toast } from '../../design/toast';
import { placeOf, type Place } from '../actions/settings-place';
import { keepPlace } from '../settings/act';
import { ActButton, Confirm, NotOffered, Part } from '../settings/parts';
import { isShort, wrongName } from './names';

type Kind = 'secret' | 'variable';
type Secret = Shelf['secrets'][number];
type Variable = Shelf['variables'][number];
/** What somebody is about to set. Without a name it is a new one. */
interface Setting {
  kind: Kind;
  name?: string;
  value?: string;
  description?: string;
}

/** What workflows get to know: secrets, whose values nobody sees again, and variables. */
export default function SecretsSection(props: { data: SecretsData }) {
  const place = () => placeOf(props.data);
  const [setting, setSetting] = createSignal<Setting>();
  const [deleting, setDeleting] = createSignal<{ kind: Kind; name: string }>();
  /** A secret that was just saved and that logs can’t hide. */
  const [short, setShort] = createSignal<string>();
  const isArchived = () => props.data.page === 'settings' && props.data.repo.archived;
  const about = () =>
    ({
      settings: t.aboutRepository,
      'organisation-settings': t.aboutOrganisation,
      'account-settings': t.aboutAccount,
      admin: '',
    })[props.data.page];
  const allOf = (kind: Kind) => `${place().values}/${kind}s`;
  const start = (kind: Kind) => () => setSetting({ kind });
  return (
    <>
      <Part title={t.secrets} about={`${t.secretsAbout} ${about()}`}>
        <Show when={!isArchived()} fallback={<NotOffered>{t.archived}</NotOffered>}>
          <button class="button" type="button" onClick={start('secret')}>
            <Icon name="plus" />
            {t.addSecret}
          </button>
        </Show>
        <Show when={short()}>
          {(name) => (
            <p class="notice wait" role="status">
              <Icon name="issue" />
              <span>{t.tooShort({ name: name() })}</span>
            </p>
          )}
        </Show>
        <Show
          when={props.data.shelf.secrets.length > 0}
          fallback={<p class="muted">{t.noSecrets}</p>}
        >
          <ul class="sheet rows things">
            <For each={props.data.shelf.secrets} keyed={(secret) => secret.name}>
              {(secret) => (
                <SecretRow
                  of={secret()}
                  fixed={isArchived()}
                  onSet={() => {
                    const { name, description } = secret();
                    setSetting({ kind: 'secret', name, description });
                  }}
                  onDelete={() => setDeleting({ kind: 'secret', name: secret().name })}
                />
              )}
            </For>
          </ul>
        </Show>
      </Part>
      <Part title={t.variables} about={t.variablesAbout}>
        <Show when={!isArchived()}>
          <button class="button quiet" type="button" onClick={start('variable')}>
            <Icon name="plus" />
            {t.addVariable}
          </button>
        </Show>
        <Show
          when={props.data.shelf.variables.length > 0}
          fallback={<p class="muted">{t.noVariables}</p>}
        >
          <ul class="sheet rows things">
            <For each={props.data.shelf.variables} keyed={(variable) => variable.name}>
              {(variable) => (
                <VariableRow
                  of={variable()}
                  fixed={isArchived()}
                  onSet={() => setSetting({ kind: 'variable', ...variable() })}
                  onDelete={() => setDeleting({ kind: 'variable', name: variable().name })}
                />
              )}
            </For>
          </ul>
        </Show>
      </Part>
      <Show when={props.data.shelf.more}>
        <p class="muted">
          {t.more({
            secrets: () => <code>{allOf('secret')}</code>,
            variables: () => <code>{allOf('variable')}</code>,
          })}
        </p>
      </Show>
      <Show when={setting()} keyed>
        {(setting) => (
          <SetValue
            of={setting}
            place={place()}
            onSaved={(name, isTooShort) =>
              setShort((now) => (isTooShort ? name : now === name ? undefined : now))
            }
            onClose={() => setSetting(undefined)}
          />
        )}
      </Show>
      <Show when={deleting()} keyed>
        {({ kind, name }) => (
          <Confirm
            title={t.deleteTitle({ name })}
            action={kind === 'secret' ? t.deleteSecret : t.deleteVariable}
            act={() =>
              change('DELETE', addressOf(place(), kind, name), undefined, {
                forget: [place().here],
              })
            }
            done={t.deleted({ name })}
            onClose={() => setDeleting(undefined)}
          >
            <p>{t.deleteAbout}</p>
          </Confirm>
        )}
      </Show>
    </>
  );
}

const addressOf = (place: Place, kind: Kind, name: string) =>
  `${place.values}/${kind}s/${encodeURIComponent(name)}`;

function SecretRow(props: { of: Secret; fixed: boolean; onSet: () => void; onDelete: () => void }) {
  return (
    <li>
      <div class="thing">
        <span class="thing-name">
          <code>{props.of.name}</code>
        </span>
        <Show when={props.of.description}>
          <span dir="auto">{props.of.description}</span>
        </Show>
        <Show
          when={props.of.set}
          fallback={
            <span class="email-state">
              <Icon name="issue" />
              {t.hasNoValue}
            </span>
          }
        >
          <span class="muted">{t.setAt({ time: () => <Time at={props.of.updated_at} /> })}</span>
        </Show>
      </div>
      <Ends {...props} name={props.of.name} words={t.setAnew} label={t.setAnewOne} />
    </li>
  );
}

function VariableRow(props: {
  of: Variable;
  fixed: boolean;
  onSet: () => void;
  onDelete: () => void;
}) {
  return (
    <li>
      <div class="thing">
        <span class="thing-name">
          <code>{props.of.name}</code>
        </span>
        <Show when={props.of.value} fallback={<span class="muted">{t.empty}</span>}>
          <code class="value-shown">{props.of.value}</code>
        </Show>
        <Show when={props.of.description}>
          <span class="muted" dir="auto">
            {props.of.description}
          </span>
        </Show>
      </div>
      <Ends {...props} name={props.of.name} words={t.change} label={t.changeOne} />
    </li>
  );
}

function Ends(props: {
  name: string;
  fixed: boolean;
  words: string;
  label: (values: { name: string }) => string;
  onSet: () => void;
  onDelete: () => void;
}) {
  return (
    <Show when={!props.fixed}>
      <div class="thing-ends">
        <ActButton label={props.label({ name: props.name })} onClick={() => props.onSet()}>
          {props.words}
        </ActButton>
        <button
          class="icon-button"
          type="button"
          aria-label={t.deleteOne({ name: props.name })}
          title={t.deleteOne({ name: props.name })}
          onClick={() => props.onDelete()}
        >
          <Icon name="bin" />
        </button>
      </div>
    </Show>
  );
}

function SetValue(props: {
  of: Setting;
  place: Place;
  onSaved: (name: string, isTooShort: boolean) => void;
  onClose: () => void;
}) {
  const { kind, name, value, description } = untrack(() => props.of);
  const isSecret = kind === 'secret';
  const back = keepPlace();
  const { busy, at, submit } = createForm<'value-name' | 'value' | 'value-description'>({
    check: (values) => {
      if (!name) {
        const wrong = wrongName(values['value-name'].trim());
        if (wrong) return { at: 'value-name', text: wrong };
      }
      if (isSecret && !values.value) return { at: 'value', text: t.enterValue };
      return undefined;
    },
    send: async (values) => {
      const { place, onSaved, onClose } = untrack(() => ({ ...props }));
      const called = (name ?? values['value-name']).trim().toUpperCase();
      const said = values['value-description'].trim();
      await change(
        isSecret || name ? 'PUT' : 'POST',
        addressOf(place, kind, called),
        isSecret
          ? { data: values.value, description: said }
          : { value: values.value, description: said },
        { forget: [place.here] },
      );
      onClose();
      if (isSecret) onSaved(called, isShort(values.value));
      toast(t.saved({ name: called }));
      setTimeout(back);
    },
    explain: (error) =>
      error.status === 400 && !name ? { at: 'value-name', text: error.message } : undefined,
  });
  const title = () => {
    if (name) return isSecret ? t.setAnewOne({ name }) : t.changeOne({ name });
    return isSecret ? t.addSecret : t.addVariable;
  };
  return (
    <Dialog title={title()} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <Show when={!name}>
          <NameField
            name="value-name"
            label={t.name}
            hint={t.nameHint}
            autocomplete="off"
            error={at('value-name')}
          />
        </Show>
        <TextArea
          name="value"
          label={t.value}
          value={value}
          hint={isSecret ? t.secretHint : undefined}
          error={at('value')}
          rows={5}
          code
        />
        <TextField
          name="value-description"
          label={t.description}
          value={description}
          hint={t.descriptionHint}
        />
        <div class="choices">
          <SendButton busy={busy()}>{t.save}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
