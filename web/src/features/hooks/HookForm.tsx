import { useNavigate } from '@solidjs/router';
import { createSignal, For, Show, untrack } from 'solid-js';
import * as settings from '#texts/settings';
import * as t from '#texts/hooks';
import { change } from '../../api/page';
import type { Hook } from '../../api/shapes-hooks';
import {
  Choices,
  FormError,
  PasswordField,
  SelectField,
  SendButton,
  TextField,
} from '../../design/Field';
import { Icon } from '../../design/Icon';
import { createSettingsForm } from '../settings/form';
import { bodyOf, losesHeader, staysSigned, wrongAt, type Field } from './body';
import {
  choiceOf,
  EVENTS,
  EVERYTHING,
  isIncluded,
  withoutIncluded,
  type Choice,
  type EventKind,
} from './events';
import { KINDS, kindOf } from './kinds';
import { hookAddress, type Place } from './place';
import './hooks.css';

const SETTING = 'webhooks.allowed_hosts';
const CONFIG = '[webhooks]\nallowed_hosts = "ci.example.com, 10.1.0.0/16"';
const NAMES = KINDS.map(({ value, name }) => ({ value, words: name }));
const METHODS = ['POST', 'GET'].map((method) => ({ value: method, words: method }));

/** Everything about a webhook. Without `hook` it makes a new one and goes there. */
export function HookForm(props: { place: Place; hook?: Hook }) {
  const navigate = useNavigate();
  const before = untrack(() => props.hook);
  const [choice, setChoice] = createSignal<Choice>(before ? choiceOf(before.events) : 'push');
  const [picked, setPicked] = createSignal<string[]>(before?.events ?? ['push']);
  const [losing, setLosing] = createSignal(false);
  const [kindName, setKind] = createSignal(before?.kind ?? 'forgejo');
  const kind = () => kindOf(kindName());
  // What is there belongs to the kind that it was entered for.
  const isSame = () => before?.kind === kindName();
  let form: HTMLFormElement | undefined;
  let made = 0;

  const wanted = () => {
    if (kind().onlyPushes) return ['push'];
    if (choice() === 'some') return withoutIncluded(picked());
    return choice() === 'all' ? EVERYTHING : ['push'];
  };

  const { busy, at, submit, keep } = createSettingsForm<Field>({
    check: (values) => {
      if (!values['hook-url'].trim() && !kind().usualUrl)
        return { at: 'hook-url', text: t.enterUrl };
      if (wanted().length === 0) return { at: 'hook-events', text: t.chooseEvent };
      return undefined;
    },
    send: async (values) => {
      const { place, hook } = props;
      const body = bodyOf(values, wanted());
      const read = (json: unknown) => (json as Hook).id;
      const options = { forget: [place.here], read };
      if (hook) await change('PATCH', `${place.api}/${hook.id}`, body, options);
      else made = await change('POST', place.api, body, options);
      // What is secret is with the server now, and no longer here.
      for (const field of form?.querySelectorAll<HTMLInputElement>('.hook-secret input') ?? [])
        if (field.type === 'checkbox') field.checked = false;
        else field.value = '';
      setLosing(false);
    },
    explain: wrongAt,
    saved: before ? t.saved : t.added,
    ...(before ? {} : { leaves: () => navigate(hookAddress(props.place, { id: made })) }),
  });

  const watch = () => {
    if (!form) return;
    const values = Object.fromEntries(new FormData(form)) as Partial<Record<Field, string>>;
    setKind(values['hook-kind'] ?? 'forgejo');
    setLosing(losesHeader(props.hook, values));
  };

  return (
    <form
      class="form"
      ref={(element) => {
        form = element;
        keep(element);
      }}
      onSubmit={submit}
      onInput={watch}
      novalidate
    >
      <FormError text={at('form')} />
      <SelectField
        name="hook-kind"
        label={t.kind}
        hint={t.kindHint}
        value={before?.kind ?? 'forgejo'}
        options={NAMES}
      />
      <TextField
        name="hook-url"
        type="url"
        label={t.url}
        hint={kind().urlHint}
        placeholder={kind().usualUrl ?? 'https://'}
        exact
        value={before?.url}
        error={at('hook-url')}
      />
      <WhichAddresses />
      <Show when={kind().target}>
        {(target) => (
          <TextField
            name="hook-target"
            label={target().label}
            hint={target().hint}
            placeholder={target().placeholder}
            exact
            value={isSame() ? before?.target : ''}
            error={at('hook-target')}
          />
        )}
      </Show>
      <Show when={kind().hasThread}>
        <TextField
          name="hook-thread"
          label={t.thread}
          hint={t.threadHint}
          exact
          value={isSame() ? before?.thread : ''}
          error={at('hook-thread')}
        />
      </Show>
      <Show when={kind().hasLogin}>
        <TextField
          name="hook-login"
          label={t.login}
          hint={t.loginHint}
          exact
          value={isSame() ? before?.login : ''}
          error={at('hook-login')}
        />
      </Show>
      <Show when={kind().secret === 'token'}>
        <Secret
          name="hook-secret"
          label={t.token}
          hint={isSame() ? t.tokenKept : t.tokenHint}
          drop=""
          error={at('hook-secret')}
        />
      </Show>
      <Show when={kind().builds}>
        <TextField
          name="hook-manifest"
          label={t.manifest}
          hint={t.manifestHint}
          exact
          value={(isSame() && before?.manifest) || '.build.yml'}
          error={at('hook-manifest')}
        />
        <SelectField
          name="hook-visibility"
          label={t.visibility}
          hint={t.visibilityHint}
          value={(isSame() && before?.visibility) || 'private'}
          options={[
            { value: 'private', words: t.buildPrivate },
            { value: 'unlisted', words: t.buildUnlisted },
            { value: 'public', words: t.buildPublic },
          ]}
        />
        <label class="choice">
          <input
            type="checkbox"
            name="hook-with-secrets"
            checked={isSame() && before?.with_secrets}
          />
          <span>
            <strong>{t.withSecrets}</strong>
            <span class="hint">{t.withSecretsHint}</span>
          </span>
        </label>
      </Show>
      <TextField
        name="hook-name"
        label={t.name}
        hint={t.nameHint}
        value={before?.name}
        error={at('hook-name')}
      />
      <Show when={!kind().onlyPushes} fallback={<p class="muted">{t.hearsPushes}</p>}>
        <div
          onChange={(event) => {
            const { name, value } = event.target as HTMLInputElement;
            if (name === 'hook-events') setChoice(value as Choice);
          }}
        >
          <Choices
            name="hook-events"
            label={t.events}
            value={choice()}
            error={at('hook-events')}
            options={[
              { value: 'push', words: t.onlyPushes, hint: t.eventPushHint },
              { value: 'all', words: t.everything, hint: t.everythingHint },
              { value: 'some', words: t.someEvents },
            ]}
          />
        </div>
        <Show when={choice() === 'some'}>
          <PickEvents picked={picked()} setPicked={setPicked} />
        </Show>
      </Show>
      <TextField
        name="hook-branches"
        label={t.branches}
        hint={t.branchesHint}
        exact
        value={before?.branch_filter ?? '*'}
        error={at('hook-branches')}
      />
      <Show when={kind().secret === 'signs'}>
        <Secret
          name="hook-secret"
          label={t.secret}
          hint={
            props.hook?.has_secret && staysSigned(props.hook.kind, kindName())
              ? t.secretKept
              : kind().isProgram
                ? t.secretHint
                : t.signHint
          }
          isThere={props.hook?.has_secret && staysSigned(props.hook.kind, kindName())}
          drop={t.dropSecret}
          error={at('hook-secret')}
        />
      </Show>
      <Show when={kind().isProgram}>
        <Secret
          name="hook-authorization"
          label={t.authorization}
          hint={props.hook?.has_authorization ? t.authorizationKept : t.authorizationHint}
          isThere={props.hook?.has_authorization}
          drop={t.dropAuthorization}
          error={at('hook-authorization')}
        />
      </Show>
      <div role="status">
        <Show when={losing()}>
          <p class="notice wait">
            <Icon name="issue" />
            <span>{t.losesHeader}</span>
          </p>
        </Show>
      </div>
      <Show when={kind().isProgram}>
        <details>
          <summary>{t.format}</summary>
          <div class="form">
            <SelectField
              name="hook-type"
              label={t.contentType}
              hint={t.contentTypeHint}
              value={before?.content_type ?? 'json'}
              options={[
                { value: 'json', words: t.asJson },
                { value: 'form', words: t.asForm },
              ]}
            />
            <SelectField
              name="hook-method"
              label={t.method}
              hint={t.methodHint}
              value={before?.method === 'GET' ? 'GET' : 'POST'}
              options={METHODS}
            />
          </div>
        </details>
      </Show>
      <label class="choice">
        <input type="checkbox" name="hook-active" checked={before?.is_active ?? true} />
        <span>
          <strong>{t.active}</strong>
          <span class="hint">{t.activeHint}</span>
        </span>
      </label>
      <SendButton busy={busy()}>{before ? settings.save : t.addThis}</SendButton>
    </form>
  );
}

/** Why the server refuses some addresses, and what an administrator can do about that. */
function WhichAddresses() {
  return (
    <details class="hook-why">
      <summary>{t.whichAddresses}</summary>
      <div class="stack prose">
        <p>{t.internalWhy}</p>
        <p>{t.internalWhen}</p>
        <p>{t.internalAllow({ command: () => <code>{SETTING}</code> })}</p>
        <pre class="hook-text sheet wraps">{CONFIG}</pre>
      </div>
    </details>
  );
}

/** Something that is never shown again: keep it, replace it or take it away. */
function Secret(props: {
  name: 'hook-secret' | 'hook-authorization';
  label: string;
  hint: string;
  isThere?: boolean;
  drop: string;
  error?: string;
}) {
  return (
    <div class="hook-secret">
      <PasswordField
        name={props.name}
        label={props.label}
        hint={props.hint}
        autocomplete="off"
        show={t.showSecret}
        error={props.error}
      />
      <Show when={props.isThere}>
        <label class="check">
          <input type="checkbox" name={`${props.name}-drop`} />
          {props.drop}
        </label>
      </Show>
    </div>
  );
}

/** Every event there is. What comes along with another one is ticked with it. */
function PickEvents(props: { picked: string[]; setPicked: (picked: string[]) => void }) {
  const pick = (name: string, isOn: boolean) => {
    const others = props.picked.filter((event) => event !== name);
    props.setPicked(isOn ? [...others, name] : others);
  };
  return (
    <div class="hook-events">
      <For each={EVENTS}>
        {(group) => (
          <fieldset class="choices-field">
            <legend>{group.words}</legend>
            <Picks events={group.events} picked={props.picked} pick={pick} />
          </fieldset>
        )}
      </For>
    </div>
  );
}

interface Picking {
  picked: string[];
  pick: (name: string, isOn: boolean) => void;
}

/** Events, each with those below it that come along. */
function Picks(props: Picking & { events: EventKind[] }) {
  return (
    <For each={props.events}>
      {(event) => (
        <>
          <Pick event={event} picked={props.picked} pick={props.pick} />
          <Show when={event.includes}>
            {(below) => (
              <div class="hook-below">
                <Picks events={below()} picked={props.picked} pick={props.pick} />
              </div>
            )}
          </Show>
        </>
      )}
    </For>
  );
}

function Pick(props: Picking & { event: EventKind }) {
  const comesAlong = () => isIncluded(props.picked, props.event.name);
  return (
    <label class="choice">
      <input
        type="checkbox"
        name="hook-event"
        value={props.event.name}
        checked={comesAlong() || props.picked.includes(props.event.name)}
        disabled={comesAlong()}
        onChange={(event) => props.pick(props.event.name, event.currentTarget.checked)}
      />
      <span>
        {props.event.words}
        <Show when={props.event.hint}>
          <span class="hint">{props.event.hint}</span>
        </Show>
      </span>
    </label>
  );
}
