import { sendJson } from './client';
import { readText } from './session';

const INVITATION = '/api/blood-source/v1/invitation';

/** What an invitation is for, as far as who holds it may know. */
export interface Invitation {
  /** The only address that can accept it, with a sign-in that confirms it. */
  email: string | null;
  /** Whether the new account administers the server. */
  is_admin: boolean;
  expires_at: Date;
}

/** The code is a secret, so it is never part of an address that the server or a proxy could log. */
export function lookUpInvitation(code: string, signal?: AbortSignal): Promise<Invitation> {
  return sendJson('POST', INVITATION, { code }, { read: readInvitation, signal });
}

/** Creates the account and signs in to it. Answers where to go. */
export function acceptInvitation(code: string, name: string, password: string): Promise<string> {
  return sendJson(
    'POST',
    `${INVITATION}/accept`,
    { code, name, password },
    { read: (json) => readText(json, 'return_to'), timeout: 30_000 },
  );
}

function readInvitation(json: unknown): Invitation {
  const { email, is_admin } = json as Record<string, unknown>;
  const expires_at = new Date(readText(json, 'expires_at'));
  if (
    !(email === null || typeof email === 'string') ||
    typeof is_admin !== 'boolean' ||
    Number.isNaN(expires_at.getTime())
  ) {
    throw new TypeError('Not an invitation');
  }
  return { email, is_admin, expires_at };
}
