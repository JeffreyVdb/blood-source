import { getJson } from './client';

export interface Status {
  version: string;
  /** The commit the server was built from. Empty when the build did not know it. */
  commit: string;
  /** Whether the database answers. */
  ready: boolean;
  /** The version of the database's tables. */
  schema: number;
}

export function getStatus(signal?: AbortSignal): Promise<Status> {
  return getJson('/api/blood-source/v1/status', { read: readStatus, signal });
}

function readStatus(json: unknown): Status {
  const { version, commit, ready, schema } = json as Record<string, unknown>;
  if (
    typeof version !== 'string' ||
    typeof commit !== 'string' ||
    typeof ready !== 'boolean' ||
    typeof schema !== 'number'
  ) {
    throw new TypeError('Not a status');
  }
  return { version, commit, ready, schema };
}
