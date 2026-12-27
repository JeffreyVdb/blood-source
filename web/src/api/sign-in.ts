import { getJson, sendJson } from './client';
import { readText } from './session';

const SIGN_IN = '/api/blood-source/v1/sign-in';

/** How people can sign in here. */
export interface Offer {
  /** The identity provider, if there is one. */
  provider: Provider | null;
  /** Whether somebody here has a password. */
  password: boolean;
}

export interface Provider {
  /** What its button says. */
  name: string;
  /** Where signing in with it begins, on this server. */
  address: string;
}

export function getOffer(signal?: AbortSignal): Promise<Offer> {
  return getJson(SIGN_IN, { read: readOffer, signal });
}

/** Begins to accept an invitation with the provider. Answers the provider's address to go to. */
export function beginWithInvitation(code: string): Promise<string> {
  // The server asks the provider first, for at most ten seconds.
  return sendJson(
    'POST',
    SIGN_IN,
    { invitation: code },
    { read: (json) => readText(json, 'address'), timeout: 20_000 },
  );
}

function readOffer(json: unknown): Offer {
  const { provider, password } = json as Record<string, unknown>;
  if (typeof password !== 'boolean' || provider === undefined) throw new TypeError('Not an offer');
  if (provider === null) return { provider, password };
  return {
    provider: { name: readText(provider, 'name'), address: readText(provider, 'address') },
    password,
  };
}
