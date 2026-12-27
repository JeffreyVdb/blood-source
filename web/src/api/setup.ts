import { getJson, sendJson } from './client';
import { readText } from './session';

const SETUP = '/api/blood-source/v1/setup';

/** Whether this server waits for its first administrator. */
export function getSetup(signal?: AbortSignal): Promise<boolean> {
  return getJson(SETUP, { read: readOpen, signal });
}

/**
 * Creates the first administrator and signs in. Answers where to go. The code is a secret, so it is
 * never part of an address that the server or a proxy could log.
 */
export function createFirst(code: string, name: string, password: string): Promise<string> {
  return sendJson(
    'POST',
    SETUP,
    { code, name, password },
    { read: (json) => readText(json, 'return_to'), timeout: 30_000 },
  );
}

function readOpen(json: unknown): boolean {
  const { open } = json as Record<string, unknown>;
  if (typeof open !== 'boolean') throw new TypeError('Not about the setup');
  return open;
}
