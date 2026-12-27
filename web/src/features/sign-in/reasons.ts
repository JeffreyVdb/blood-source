/**
 * Why a sign-in with the provider did not work. The server puts one of these codes into the
 * address of the sign-in page. They are listed in server/src/web/signin.blood too.
 */
export const REASONS: Record<string, string> = {
  cancelled: 'The sign-in was cancelled at the provider.',
  expired:
    'This sign-in took longer than 10 minutes, was used already, or began in another browser. Sign in again.',
  'needs-invitation':
    'There is no account for you here yet. Ask an administrator of this server for an invitation.',
  'bad-invitation':
    'This invitation is no longer valid. It may have expired or been used. Ask for a new one.',
  'other-email':
    'The invitation is for another email address, or the provider has not confirmed yours. Open the link of the invitation again and choose the right account.',
  'identity-taken':
    'This identity belongs to another account here, so it was not connected. Sign in to that account and disconnect it there first.',
  disabled: 'Your account is disabled. Ask an administrator of this server.',
  'provider-down':
    'The provider is not responding. Try again in a moment, or sign in with a password if you have one.',
  'provider-setup':
    'The sign-in with the provider is not set up correctly. An administrator finds the reason in the log of the server.',
  'provider-refused': 'The provider did not accept this sign-in. Try again.',
  'provider-untrusted':
    'The answer of the provider could not be verified, so nobody was signed in. An administrator finds the reason in the log of the server.',
  busy: 'The server is busy. Try again in a moment.',
};

/** A sentence for `code`, which can be anything that somebody put into the address. */
export function reason(code: string | undefined): string | undefined {
  if (!code) return undefined;
  return Object.hasOwn(REASONS, code)
    ? REASONS[code]
    : 'The sign-in did not work. Try again. If it keeps failing, ask an administrator of this server.';
}
