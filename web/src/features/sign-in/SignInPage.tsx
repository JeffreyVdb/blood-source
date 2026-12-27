import { useLocation } from '@solidjs/router';
import { createSignal, Match, onSettled, Show, Switch } from 'solid-js';
import { ApiError } from '../../api/client';
import { signIn } from '../../api/session';
import { getOffer, type Offer } from '../../api/sign-in';
import { createForm } from '../../app/form';
import { leaveTo } from '../../app/leave';
import { Problem } from '../../app/Problem';
import { useSession } from '../../app/session';
import { SignOutButton } from '../../app/AccountMenu';
import { FormError, NameField, PasswordField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Front } from './Front';
import { reason } from './reasons';

export default function SignInPage() {
  const location = useLocation();
  const { session } = useSession();
  const { offer, error, ask } = createOffer();
  const query = (name: string) => new URLSearchParams(location.search).get(name) ?? undefined;
  const returnTo = () => query('redirect_to') ?? '/';
  const known = () => (session().state === 'asking' ? undefined : offer());

  return (
    <Front title="Sign in" say="One account for Git, for the web and for your agents.">
      <Switch fallback={<p class="muted late">Loading…</p>}>
        <Match when={session().person}>
          {(person) => (
            <div class="sign-in">
              <p>
                You are signed in as <strong class="address">{person().name}</strong>.
              </p>
              <p>
                <a href="/">Go to the start page</a>
              </p>
              <SignOutButton then="/user/login" />
            </div>
          )}
        </Match>
        <Match when={error()}>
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
        <Match when={known()}>
          {(offer) => (
            <div class="sign-in">
              <FormError text={reason(query('error'))} />
              <Ways offer={offer()} returnTo={returnTo()} />
            </div>
          )}
        </Match>
      </Switch>
    </Front>
  );
}

function Ways(props: { offer: Offer; returnTo: string }) {
  return (
    <>
      <Show when={props.offer.provider}>
        {(provider) => (
          // The server answers this address, not the interface.
          <a
            class="button large"
            rel="external"
            href={`${provider().address}?redirect_to=${encodeURIComponent(props.returnTo)}`}
          >
            <span class="fits">{provider().name}</span>
          </a>
        )}
      </Show>
      <Show when={props.offer.password}>
        <Show when={props.offer.provider}>
          <h2 class="title">Or sign in with a password</h2>
        </Show>
        <PasswordForm returnTo={props.returnTo} quiet={props.offer.provider !== null} />
      </Show>
      <Show when={props.offer.provider || props.offer.password} fallback={<NothingOffered />}>
        <p class="muted">New here? You need an invitation from an administrator of this server.</p>
      </Show>
    </>
  );
}

function PasswordForm(props: { returnTo: string; quiet: boolean }) {
  const { busy, at, submit } = createForm<'name' | 'password'>({
    check: ({ name, password }) => {
      if (!name.trim()) return { at: 'name', text: 'Enter the name of your account.' };
      if (!password) return { at: 'password', text: 'Enter your password.' };
      return undefined;
    },
    send: async ({ name, password }) =>
      leaveTo(await signIn(name.trim(), password, props.returnTo)),
    explain: (error) =>
      error.code === 'wrong-password'
        ? { at: 'password', text: error.message }
        : { at: 'form', text: error.message },
  });

  return (
    <form class="sign-in-form" onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <NameField
        name="name"
        label="Account name"
        autocomplete="username"
        error={at('name')}
        invalid={at('password') !== undefined}
      />
      <PasswordField
        name="password"
        label="Password"
        autocomplete="current-password"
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
        Sign in
      </button>
    </form>
  );
}

/** A server without a provider, on which nobody has a password: most likely a new one. */
function NothingOffered() {
  return (
    <div class="notice">
      <Icon name="issue" />
      <div class="sign-in-help">
        <p>
          <strong>Nobody can sign in to this server yet.</strong>
        </p>
        <p>If you run it, create the first administrator on its command line:</p>
        <pre class="code sheet" tabindex="0" aria-label="Command">
          blood-source admin person create NAME --admin <span class="option">--password-stdin</span>
        </pre>
        <p>
          Or connect an identity provider.{' '}
          <a href="https://github.com/JeffreyVdb/blood-source/blob/main/docs/SIGN-IN.md">
            How to set up signing in
          </a>
        </p>
      </div>
    </div>
  );
}

/** Asks the server how people can sign in, once now and again on `ask`. */
function createOffer() {
  const [answer, setAnswer] = createSignal<{ offer?: Offer; error?: ApiError }>({});
  const left = new AbortController();
  const ask = async () => {
    try {
      setAnswer({ offer: await getOffer(left.signal) });
    } catch (error) {
      if (left.signal.aborted) return;
      if (!(error instanceof ApiError)) throw error;
      setAnswer({ error });
    }
  };
  onSettled(() => {
    void ask();
    return () => left.abort();
  });
  return { offer: () => answer().offer, error: () => answer().error, ask };
}
