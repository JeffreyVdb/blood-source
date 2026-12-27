import { ApiError, getJson, sendJson } from './client';

const SESSION = '/api/blood-source/v1/session';

/** Who is signed in, in this browser. */
export interface Person {
  name: string;
  full_name: string;
  is_admin: boolean;
}

/** The person who is signed in, or null when nobody is. */
export async function getSession(signal?: AbortSignal): Promise<Person | null> {
  try {
    return await getJson(SESSION, { read: readPerson, signal });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

/** Signs in, and answers where to go: `returnTo` if it is a page of this server, else the start. */
export function signIn(name: string, password: string, returnTo: string): Promise<string> {
  return sendJson(
    'POST',
    SESSION,
    { name, password, return_to: returnTo },
    // The server takes its time to check a password, and lets only a few be checked at once.
    { read: (json) => readText(json, 'return_to'), timeout: 30_000 },
  );
}

export function signOut(): Promise<void> {
  return sendJson('DELETE', SESSION, undefined, { read: () => undefined, mine: true });
}

function readPerson(json: unknown): Person {
  const { name, full_name, is_admin } = json as Record<string, unknown>;
  if (typeof name !== 'string' || typeof full_name !== 'string' || typeof is_admin !== 'boolean') {
    throw new TypeError('Not a person');
  }
  return { name, full_name, is_admin };
}

export function readText(json: unknown, key: string): string {
  const value = (json as Record<string, unknown>)[key];
  if (typeof value !== 'string') throw new TypeError(`No ${key}`);
  return value;
}
