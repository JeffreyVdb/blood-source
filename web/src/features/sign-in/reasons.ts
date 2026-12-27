import * as t from '#texts/sign-in-reasons';

/**
 * Why a sign-in with the provider did not work. The server puts one of these codes into the
 * address of the sign-in page. They are listed in server/src/web/signin.blood too.
 */
export const REASONS: Record<string, string> = {
  cancelled: t.cancelled,
  expired: t.expired,
  'needs-invitation': t.needsInvitation,
  'bad-invitation': t.badInvitation,
  'other-email': t.otherEmail,
  'identity-taken': t.identityTaken,
  disabled: t.disabled,
  'provider-down': t.providerDown,
  'provider-setup': t.providerSetup,
  'provider-refused': t.providerRefused,
  'provider-untrusted': t.providerUntrusted,
  busy: t.busy,
};

/** A sentence for `code`, which can be anything that somebody put into the address. */
export function reason(code: string | undefined): string | undefined {
  if (!code) return undefined;
  return Object.hasOwn(REASONS, code) ? REASONS[code] : t.other;
}
