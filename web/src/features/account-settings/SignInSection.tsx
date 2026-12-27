import { useLocation } from '@solidjs/router';
import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/account-settings';
import * as settings from '#texts/settings';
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
      <Part title={settings.identityProvider} about={t.providerAbout}>
        <Show when={identities().length > 0}>
          <ul class="sheet rows things">
            <For each={identities()}>
              {(identity) => (
                <li>
                  <Icon name="link" />
                  <div class="thing">
                    <span class="thing-name">{identity.issuer}</span>
                    <span class="muted">
                      {t.knownAs({ subject: () => <code>{identity.subject}</code> })}
                    </span>
                    <span class="muted">
                      <Show
                        when={identity.last_used_at}
                        fallback={t.connectedNotUsed({
                          time: () => <Time at={identity.connected_at} />,
                        })}
                      >
                        {(at) =>
                          t.connectedUsed({
                            connected: () => <Time at={identity.connected_at} />,
                            used: () => <Time at={at()} />,
                          })
                        }
                      </Show>
                    </span>
                  </div>
                  <Show when={props.data.password || identities().length > 1}>
                    <ActButton
                      label={t.disconnectProvider({ provider: identity.issuer })}
                      onClick={() => setRemoving(identity)}
                    >
                      {t.disconnect}
                    </ActButton>
                  </Show>
                </li>
              )}
            </For>
          </ul>
          <Show when={!props.data.password && identities().length === 1}>
            <NotOffered>{t.onlyWay}</NotOffered>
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
              title={t.disconnectTitle}
              action={t.disconnect}
              password={props.data.password}
              act={(password) =>
                changeHere('DELETE', IDENTITIES, {
                  issuer: identity.issuer,
                  subject: identity.subject,
                  ...(props.data.password ? { password } : {}),
                })
              }
              done={t.disconnected}
              onClose={() => setRemoving(undefined)}
            >
              <p>
                {t.disconnectAbout({
                  provider: () => <strong>{identity.issuer}</strong>,
                  subject: () => <code>{identity.subject}</code>,
                })}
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
  let address = '';
  const { busy, at, submit, keep } = createSettingsForm<'connect-password'>({
    check: (values) =>
      props.password && !values['connect-password']
        ? { at: 'connect-password', text: settings.enterPassword }
        : undefined,
    send: async (values) => {
      address = await change(
        'POST',
        IDENTITIES,
        props.password ? { password: values['connect-password'] } : {},
        { forget: [], read: (json) => readText(json, 'address') },
      );
    },
    leaves: () => leaveTo(address),
    explain: (error) => {
      if (error.code === 'wrong-password')
        return { at: 'connect-password', text: settings.wrongPassword };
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
          label={settings.yourPassword}
          autocomplete="current-password"
          hint={t.connectPasswordHint}
          error={at('connect-password')}
        />
      </Show>
      <SendButton busy={busy()} quiet>
        {props.another
          ? t.connectAnother({ provider: props.name })
          : t.connect({ provider: props.name })}
      </SendButton>
    </form>
  );
}

const SignInAgain = () => (
  <p>
    {t.signInAgain({
      link: (words) => (
        <a href={`/user/login?redirect_to=${encodeURIComponent(`${HERE}/sign-in`)}`}>{words}</a>
      ),
    })}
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
        return { at: 'current-password', text: t.enterCurrentPassword };
      if ([...values['new-password']].length < LEAST_CHARACTERS)
        return { at: 'new-password', text: t.passwordTooShort({ count: LEAST_CHARACTERS }) };
      return undefined;
    },
    send: (values) =>
      changeHere('PUT', `${BASE}/password`, {
        ...(has() ? { current: values['current-password'] } : {}),
        password: values['new-password'],
      }),
    adds: true,
    saved: t.passwordSet,
    explain: (error) => {
      if (error.code === 'wrong-password')
        return { at: 'current-password', text: settings.wrongPassword };
      if (error.status === 422) return { at: 'new-password', text: error.message };
      if (isTooOld(error)) setTooOld(true);
      return undefined;
    },
  });
  return (
    <Part title={t.password} about={has() ? t.passwordAbout : t.noPasswordAbout}>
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
            label={t.currentPassword}
            autocomplete="current-password"
            error={at('current-password')}
          />
        </Show>
        <PasswordField
          name="new-password"
          label={t.newPassword}
          autocomplete="new-password"
          hint={t.passwordHint({ count: LEAST_CHARACTERS })}
          error={at('new-password')}
        />
        <SendButton busy={busy()}>{has() ? t.changePassword : t.setPassword}</SendButton>
      </form>
    </Part>
  );
}

function endInWords({ user_agent, address }: Session): string {
  const browser = browserInWords(user_agent);
  return address ? t.endSession({ browser, address }) : t.endSessionUnknown({ browser });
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
      t.sessionEnded,
    );
  const endOthers = () =>
    act.run('others', () => changeHere('DELETE', `${BASE}/sessions`), t.othersEnded);
  return (
    <Part title={t.sessions} about={t.sessionsAbout}>
      <FormError text={act.error()} />
      <ul class="sheet rows things">
        <For each={ordered()} keyed={(session) => session.id}>
          {(session) => (
            <li>
              <div class="thing">
                <span class="thing-name">
                  <span title={session().user_agent}>{browserInWords(session().user_agent)}</span>
                  <Show when={session().current}>
                    <span class="label">{t.thisBrowser}</span>
                  </Show>
                </span>
                <span class="muted">
                  {session().address
                    ? t.sessionFrom({
                        address: () => <span class="mono">{session().address}</span>,
                        time: () => <Time at={session().last_seen_at} />,
                      })
                    : t.sessionFromUnknown({
                        time: () => <Time at={session().last_seen_at} />,
                      })}
                </span>
                <span class="muted">
                  {t.sessionTimes({
                    start: () => <Time at={session().created_at} />,
                    end: () => <Time at={session().expires_at} />,
                  })}
                </span>
              </div>
              <Show when={!session().current}>
                <ActButton
                  label={endInWords(session())}
                  busy={act.busy(`end ${session().id}`)}
                  onClick={() => void end(session())}
                >
                  {t.end}
                </ActButton>
              </Show>
            </li>
          )}
        </For>
      </ul>
      <Show when={others() > 0}>
        <ActButton busy={act.busy('others')} onClick={() => void endOthers()}>
          {t.endOthers}
        </ActButton>
      </Show>
    </Part>
  );
}
