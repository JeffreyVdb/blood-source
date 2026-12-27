import { useLocation } from '@solidjs/router';
import { createSignal, For, Show } from 'solid-js';
import type { ApiError } from '../../api/client';
import { change } from '../../api/page';
import type { Identity, Session, WaysInData } from '../../api/shapes-settings';
import { readText } from '../../api/session';
import { leaveTo } from '../../app/leave';
import { useSession } from '../../app/session';
import { FormError, PasswordField, SendButton } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { createAct } from '../settings/act';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, NotOffered, Part } from '../settings/parts';
import { browserInWords } from '../settings/words';
import { reason } from '../sign-in/reasons';
import { changeHere, HERE } from './api';

const BASE = '/api/blood-source/v1';
const IDENTITIES = `${BASE}/identities`;

export default function SignInSection(props: { data: WaysInData }) {
  const location = useLocation();
  const problem = () => reason(new URLSearchParams(location.search).get('error') ?? undefined);
  return (
    <>
      <FormError text={problem()} />
      <Provider data={props.data} />
      <Password data={props.data} />
      <Sessions data={props.data} />
    </>
  );
}

/** What the server says when a session is too old for something that lets somebody in. */
const isTooOld = (error: ApiError) => error.code === 'sign-in-again';

function Provider(props: { data: WaysInData }) {
  const [removing, setRemoving] = createSignal<Identity>();
  const identities = () => props.data.identities;
  return (
    <Show when={props.data.provider || identities().length > 0}>
      <Part
        title="Identity provider"
        about="You can sign in with it instead of a password. A connection belongs to one account only."
      >
        <Show when={identities().length > 0}>
          <ul class="sheet rows things">
            <For each={identities()}>
              {(identity) => (
                <li>
                  <Icon name="link" />
                  <div class="thing">
                    <span class="thing-name">{identity.issuer}</span>
                    <span class="muted">
                      Known there as <code>{identity.subject}</code>
                    </span>
                    <span class="muted">
                      Connected <Time at={identity.connected_at} />
                      <Show when={identity.last_used_at} fallback=", not used yet">
                        {(at) => (
                          <>
                            , last used <Time at={at()} />
                          </>
                        )}
                      </Show>
                    </span>
                  </div>
                  <Show when={props.data.password || identities().length > 1}>
                    <ActButton
                      label={`Disconnect ${identity.issuer}`}
                      onClick={() => setRemoving(identity)}
                    >
                      Disconnect
                    </ActButton>
                  </Show>
                </li>
              )}
            </For>
          </ul>
          <Show when={!props.data.password && identities().length === 1}>
            <NotOffered>
              This is your only way to sign in, so it can’t be disconnected. Set a password first.
            </NotOffered>
          </Show>
        </Show>
        <Show when={props.data.provider}>
          {(name) => (
            <Connect
              name={name()}
              password={props.data.password}
              another={identities().length > 0}
            />
          )}
        </Show>
        <Show when={removing()} keyed>
          {(identity) => (
            <Confirm
              title="Disconnect the identity provider?"
              action="Disconnect"
              password={props.data.password}
              act={(password) =>
                changeHere('DELETE', IDENTITIES, {
                  issuer: identity.issuer,
                  subject: identity.subject,
                  ...(props.data.password ? { password } : {}),
                })
              }
              done="It is disconnected, and your other sessions have ended."
              onClose={() => setRemoving(undefined)}
            >
              <p>
                You can then no longer sign in with <strong>{identity.issuer}</strong> as{' '}
                <code>{identity.subject}</code>. All your other sessions end at once.
              </p>
            </Confirm>
          )}
        </Show>
      </Part>
    </Show>
  );
}

/** Goes to the provider and comes back to this page, connected or with a reason why not. */
function Connect(props: { name: string; password: boolean; another: boolean }) {
  const [tooOld, setTooOld] = createSignal(false);
  const { busy, at, submit, keep } = createSettingsForm<'connect-password'>({
    check: (values) =>
      props.password && !values['connect-password']
        ? { at: 'connect-password', text: 'Enter your password.' }
        : undefined,
    send: async (values) => {
      const address = await change(
        'POST',
        IDENTITIES,
        props.password ? { password: values['connect-password'] } : {},
        { forget: [], read: (json) => readText(json, 'address') },
      );
      await leaveTo(address);
    },
    explain: (error) => {
      if (error.code === 'wrong-password')
        return { at: 'connect-password', text: 'This is not your password.' };
      if (isTooOld(error)) setTooOld(true);
      return undefined;
    },
  });
  return (
    <form class="form" ref={keep} onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <Show when={tooOld()}>
        <SignInAgain />
      </Show>
      <Show when={props.password}>
        <PasswordField
          name="connect-password"
          label="Your password"
          autocomplete="current-password"
          hint="Asked once more, so that nobody else can do this in a browser that you left open."
          error={at('connect-password')}
        />
      </Show>
      <SendButton busy={busy()} quiet>
        {props.another ? `Connect another: ${props.name}` : `Connect: ${props.name}`}
      </SendButton>
    </form>
  );
}

const SignInAgain = () => (
  <p>
    <a href={`/user/login?redirect_to=${encodeURIComponent(`${HERE}/sign-in`)}`}>
      Go to the sign-in page
    </a>
    , sign out there and sign in again. You come back here.
  </p>
);

const LEAST_CHARACTERS = 12;

function Password(props: { data: WaysInData }) {
  const has = () => props.data.password;
  const { session } = useSession();
  const [tooOld, setTooOld] = createSignal(false);
  const { busy, at, submit, keep } = createSettingsForm<'current-password' | 'new-password'>({
    check: (values) => {
      if (has() && !values['current-password'])
        return { at: 'current-password', text: 'Enter the password you have now.' };
      if ([...values['new-password']].length < LEAST_CHARACTERS)
        return { at: 'new-password', text: `Use at least ${LEAST_CHARACTERS} characters.` };
      return undefined;
    },
    send: (values) =>
      changeHere('PUT', `${BASE}/password`, {
        ...(has() ? { current: values['current-password'] } : {}),
        password: values['new-password'],
      }),
    adds: true,
    saved: 'The new password is set, and your other sessions have ended.',
    explain: (error) => {
      if (error.code === 'wrong-password')
        return { at: 'current-password', text: 'This is not your password.' };
      if (error.status === 422) return { at: 'new-password', text: error.message };
      if (isTooOld(error)) setTooOld(true);
      return undefined;
    },
  });
  return (
    <Part
      title="Password"
      about={
        has()
          ? 'A new password ends all your other sessions. Tokens and keys go on working.'
          : 'You have none. With one, you can also sign in when the identity provider is down.'
      }
    >
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <Show when={tooOld()}>
          <SignInAgain />
        </Show>
        {/* For password managers, which want to know whose password it is. */}
        <input
          type="text"
          autocomplete="username"
          value={session().person?.name ?? ''}
          readonly
          hidden
        />
        <Show when={has()}>
          <PasswordField
            name="current-password"
            label="Password you have now"
            autocomplete="current-password"
            error={at('current-password')}
          />
        </Show>
        <PasswordField
          name="new-password"
          label="New password"
          autocomplete="new-password"
          hint={`At least ${LEAST_CHARACTERS} characters. A few random words work well.`}
          error={at('new-password')}
        />
        <SendButton busy={busy()}>{has() ? 'Change the password' : 'Set a password'}</SendButton>
      </form>
    </Part>
  );
}

function Sessions(props: { data: WaysInData }) {
  const act = createAct();
  const others = () => props.data.sessions.filter((session) => !session.current).length;
  // The one of this browser first: people look for the others.
  const ordered = () =>
    [...props.data.sessions].sort((a, b) => Number(b.current) - Number(a.current));
  const end = (session: Session) =>
    act.run(
      `end ${session.id}`,
      () => changeHere('DELETE', `${BASE}/sessions/${session.id}`),
      'The session has ended.',
    );
  const endOthers = () =>
    act.run(
      'others',
      () => changeHere('DELETE', `${BASE}/sessions`),
      'All other sessions have ended.',
    );
  return (
    <Part
      title="Sessions"
      about="Where you are signed in with a browser. End those that you don’t know, then change your password."
    >
      <FormError text={act.error()} />
      <ul class="sheet rows things">
        <For each={ordered()} keyed={(session) => session.id}>
          {(session) => (
            <li>
              <div class="thing">
                <span class="thing-name">
                  <span title={session().user_agent}>{browserInWords(session().user_agent)}</span>
                  <Show when={session().current}>
                    <span class="label">This browser</span>
                  </Show>
                </span>
                <span class="muted">
                  <Show when={session().address} fallback="Address not known">
                    From <span class="mono">{session().address}</span>
                  </Show>
                  , last used <Time at={session().last_seen_at} />
                </span>
                <span class="muted">
                  Signed in <Time at={session().created_at} />, ends{' '}
                  <Time at={session().expires_at} />
                </span>
              </div>
              <Show when={!session().current}>
                <ActButton
                  label={`End the session of ${browserInWords(session().user_agent)} from ${session().address}`}
                  busy={act.busy(`end ${session().id}`)}
                  onClick={() => void end(session())}
                >
                  End
                </ActButton>
              </Show>
            </li>
          )}
        </For>
      </ul>
      <Show when={others() > 0}>
        <ActButton busy={act.busy('others')} onClick={() => void endOthers()}>
          End all other sessions
        </ActButton>
      </Show>
    </Part>
  );
}
