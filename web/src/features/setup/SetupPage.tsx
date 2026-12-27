import { useLocation } from '@solidjs/router';
import { createSignal, Match, onSettled, Show, Switch } from 'solid-js';
import * as common from '#texts/common';
import * as fields from '#texts/fields';
import * as invite from '#texts/invite';
import * as t from '#texts/setup';
import { ApiError } from '../../api/client';
import { createFirst, getSetup } from '../../api/setup';
import { createForm } from '../../app/form';
import { leaveTo } from '../../app/leave';
import { Problem } from '../../app/Problem';
import { FormError, NameField, PasswordField, SendButton } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Front } from '../sign-in/Front';
import './setup.css';

/** What the server asks of a password: characters, and bytes at most. */
const LEAST_CHARACTERS = 12;
const MOST_BYTES = 1024;

/**
 * Where the link in the log of a new server leads: /setup#CODE. A browser keeps the part after # to
 * itself, so the code is in no log of requests and in no Referer.
 */
export default function SetupPage() {
  const [known, setKnown] = createSignal<{ open?: boolean; error?: ApiError }>({});
  const left = new AbortController();
  const ask = async () => {
    try {
      setKnown({ open: await getSetup(left.signal) });
    } catch (error) {
      if (left.signal.aborted) return;
      if (!(error instanceof ApiError)) throw error;
      setKnown({ error });
    }
  };
  onSettled(() => {
    void ask();
    return () => left.abort();
  });

  return (
    <Front title={t.title} say={t.lead}>
      <Switch fallback={<p class="muted late">{fields.wait}</p>}>
        <Match when={known().error}>
          {(error) => (
            <div class="sign-in">
              <div class="notice fail on-clot" role="alert">
                <Icon name="issue" />
                <Problem error={error()} />
              </div>
              <button class="button" type="button" onClick={ask}>
                {common.tryAgain}
              </button>
            </div>
          )}
        </Match>
        <Match when={known().open === false}>
          <p role="status">{t.closed({ link: (words) => <a href="/user/login">{words}</a> })}</p>
        </Match>
        <Match when={known().open}>
          <First onClosed={() => setKnown({ open: false })} />
        </Match>
      </Switch>
    </Front>
  );
}

/** What somebody typed as the code. Some paste the whole link. */
const codeIn = (typed: string) => typed.slice(typed.lastIndexOf('#') + 1).trim();

function First(props: { onClosed: () => void }) {
  const location = useLocation();
  const given = () => location.hash.replace(/^#/, '');
  const { busy, at, submit } = createForm<'code' | 'name' | 'password'>({
    check: ({ code, name, password }) => {
      if (!codeIn(code)) return { at: 'code', text: t.enterCode };
      if (!name.trim()) return { at: 'name', text: invite.chooseName };
      if ([...password].length < LEAST_CHARACTERS)
        return { at: 'password', text: invite.useAtLeast({ count: LEAST_CHARACTERS }) };
      if (new TextEncoder().encode(password).length > MOST_BYTES)
        return { at: 'password', text: invite.tooLong };
      return undefined;
    },
    send: async ({ code, name, password }) =>
      leaveTo(await createFirst(codeIn(code), name.trim(), password)),
    explain: (error) => {
      if (error.code === 'setup-closed') props.onClosed();
      const { message: text } = error;
      if (error.code === 'bad-setup-code' || error.status === 429) return { at: 'code', text };
      // The password was checked before it was sent, so what the server finds wrong is the name.
      return { at: error.status === 422 ? 'name' : 'form', text };
    },
  });

  return (
    <form class="sign-in-form" onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <div class="setup-code">
        <NameField
          name="code"
          label={t.code}
          autocomplete="off"
          value={given()}
          hint={given() ? t.codeGiven : t.codeHint}
          error={at('code')}
        />
      </div>
      <Show when={!given()} fallback={<WhereItIs />}>
        <WhereItIs open />
      </Show>
      <NameField
        name="name"
        label={fields.accountName}
        autocomplete="username"
        hint={invite.nameHint}
        error={at('name')}
      />
      <PasswordField
        name="password"
        label={fields.password}
        autocomplete="new-password"
        hint={invite.passwordHint({ count: LEAST_CHARACTERS })}
        error={at('password')}
      />
      <SendButton busy={busy()}>{t.create}</SendButton>
    </form>
  );
}

/** What one types, and so the same in every language. */
const SYSTEMD = 'journalctl -u blood-source';
const COMPOSE = 'docker compose logs';
const PODMAN = 'podman logs blood-source';
/** How the link in the log ends, before the code. */
const END = '/setup#…';

/** For people who never looked at the log of a program. */
function WhereItIs(props: { open?: boolean }) {
  return (
    <details class="setup-help" open={props.open}>
      <summary>{t.where}</summary>
      <p>{t.whereLog({ end: () => <code>{END}</code> })}</p>
      <dl>
        <dt>{t.asService}</dt>
        <dd>
          <Command text={SYSTEMD} />
        </dd>
        <dt>{t.inContainer}</dt>
        <dd>
          <Command text={COMPOSE} />
        </dd>
        <dd>
          <Command text={PODMAN} />
        </dd>
        <dt>{t.inTerminal}</dt>
        <dd>{t.sameWindow}</dd>
      </dl>
      <p>{t.newest}</p>
    </details>
  );
}

const Command = (props: { text: string }) => (
  <pre class="code sheet" tabindex="0" aria-label={t.command}>
    {props.text}
  </pre>
);
