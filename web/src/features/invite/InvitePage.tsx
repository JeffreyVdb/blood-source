import { useLocation } from '@solidjs/router';
import { createMemo, createSignal, Match, onSettled, Show, Switch } from 'solid-js';
import { ApiError, inWords } from '../../api/client';
import { acceptInvitation, lookUpInvitation, type Invitation } from '../../api/invitation';
import { beginWithInvitation, getOffer, type Provider } from '../../api/sign-in';
import { SignOutButton } from '../../app/AccountMenu';
import { createForm } from '../../app/form';
import { leaveTo } from '../../app/leave';
import { Problem } from '../../app/Problem';
import { useSession } from '../../app/session';
import { FormError, NameField, PasswordField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Front } from '../sign-in/Front';

/** What the server asks of a password: characters, and bytes at most. */
const LEAST_CHARACTERS = 12;
const MOST_BYTES = 1024;

interface Known {
  invitation?: Invitation;
  provider?: Provider | null;
  error?: ApiError;
}

/**
 * Where the link of an invitation leads: /invite#CODE. A browser keeps the part after # to
 * itself, so the code is in no log and in no Referer.
 */
export default function InvitePage() {
  const location = useLocation();
  const { session } = useSession();
  const code = createMemo(() => location.hash.replace(/^#/, ''));
  const [known, setKnown] = createSignal<Known>({});
  const left = new AbortController();

  const ask = async () => {
    try {
      const [invitation, offer] = await Promise.all([
        lookUpInvitation(code(), left.signal),
        getOffer(left.signal),
      ]);
      setKnown({ invitation, provider: offer.provider });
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
  const isBad = () => known().error?.status === 403;

  return (
    <Front title="Accept your invitation" say="It creates your account on this server.">
      <Switch fallback={<p class="muted late">Loading…</p>}>
        <Match when={session().person}>
          {(person) => (
            <div class="sign-in">
              <p>
                You are signed in as <strong class="address">{person().name}</strong>. An invitation
                creates a new account. If you want one, sign out and open the link again.
              </p>
              <p>
                <a href="/">Go to the start page</a>
              </p>
              <SignOutButton />
            </div>
          )}
        </Match>
        <Match when={isBad()}>
          <div class="sign-in">
            <FormError text={known().error?.message} />
            <p>
              If you have an account already, <a href="/user/login">sign in</a>.
            </p>
          </div>
        </Match>
        <Match when={known().error}>
          {(error) => (
            <div class="sign-in">
              <div class="notice fail on-clot" role="alert">
                <Icon name="issue" />
                <Problem error={error()} />
              </div>
              <button class="button" type="button" onClick={ask}>
                Try again
              </button>
            </div>
          )}
        </Match>
        <Match when={session().state !== 'asking' && known().invitation}>
          {(invitation) => (
            <Accept code={code()} invitation={invitation()} provider={known().provider ?? null} />
          )}
        </Match>
      </Switch>
    </Front>
  );
}

function Accept(props: { code: string; invitation: Invitation; provider: Provider | null }) {
  const until = () =>
    props.invitation.expires_at.toLocaleString(undefined, {
      dateStyle: 'long',
      timeStyle: 'short',
    });

  return (
    <div class="sign-in">
      <p>
        This invitation creates your account on this server
        {props.invitation.is_admin ? ', as an administrator' : ''}. It is valid until {until()}.
      </p>
      <Show when={props.invitation.email}>
        {(email) => (
          <p>
            It is for <strong class="address">{email()}</strong>. Only a sign-in that confirms this
            address can accept it.
          </p>
        )}
      </Show>
      <Show when={props.provider}>
        {(provider) => <WithProvider code={props.code} name={provider().name} />}
      </Show>
      <Show
        when={!props.invitation.email}
        fallback={
          <Show when={!props.provider}>
            <FormError text="This invitation needs an identity provider, and this server has none. Ask for one that is not limited to an email address." />
          </Show>
        }
      >
        <Show when={props.provider}>
          <h2 class="title">Or choose a password</h2>
        </Show>
        <WithPassword code={props.code} quiet={props.provider !== null} />
      </Show>
    </div>
  );
}

function WithProvider(props: { code: string; name: string }) {
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal<string>();
  const begin = async () => {
    if (busy()) return;
    setError(undefined);
    setBusy(true);
    try {
      leaveTo(await beginWithInvitation(props.code));
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      setBusy(false);
      setError(inWords(error));
    }
  };

  return (
    <>
      <FormError text={error()} />
      <button
        class="button large"
        type="button"
        aria-busy={busy() ? 'true' : 'false'}
        onClick={begin}
      >
        <Show when={busy()}>
          <Icon name="wait" />
        </Show>
        <span class="fits">{props.name}</span>
      </button>
    </>
  );
}

function WithPassword(props: { code: string; quiet: boolean }) {
  const { busy, at, submit } = createForm<'name' | 'password'>({
    check: ({ name, password }) => {
      if (!name.trim()) return { at: 'name', text: 'Choose a name for your account.' };
      if ([...password].length < LEAST_CHARACTERS)
        return { at: 'password', text: `Use at least ${LEAST_CHARACTERS} characters.` };
      if (new TextEncoder().encode(password).length > MOST_BYTES)
        return { at: 'password', text: 'This password is too long.' };
      return undefined;
    },
    send: async ({ name, password }) =>
      leaveTo(await acceptInvitation(props.code, name.trim(), password)),
    // The password was checked before it was sent, so what the server finds wrong is the name.
    explain: (error) =>
      error.status === 409 || error.status === 422
        ? { at: 'name', text: error.message }
        : { at: 'form', text: error.message },
  });

  return (
    <form class="sign-in-form" onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <NameField
        name="name"
        label="Account name"
        autocomplete="username"
        hint="Part of the address of your repositories. Letters and digits, with - _ or . between them."
        error={at('name')}
      />
      <PasswordField
        name="password"
        label="Password"
        autocomplete="new-password"
        hint={`At least ${LEAST_CHARACTERS} characters. A few random words work well.`}
        error={at('password')}
      />
      <button
        class={['button', { quiet: props.quiet }]}
        type="submit"
        aria-busy={busy() ? 'true' : 'false'}
      >
        <Show when={busy()}>
          <Icon name="wait" />
        </Show>
        Create account
      </button>
    </form>
  );
}
