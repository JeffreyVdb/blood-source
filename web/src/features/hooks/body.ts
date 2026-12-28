import type { ApiError } from '../../api/client';
import type { Hook } from '../../api/shapes-hooks';
import type { Wrong } from '../../app/form';
import { kindOf } from './kinds';

/** The fields of the form of a webhook. */
export type Field =
  | 'hook-url'
  | 'hook-name'
  | 'hook-events'
  | 'hook-branches'
  | 'hook-secret'
  | 'hook-secret-drop'
  | 'hook-authorization'
  | 'hook-authorization-drop'
  | 'hook-type'
  | 'hook-method'
  | 'hook-kind'
  | 'hook-target'
  | 'hook-thread'
  | 'hook-login'
  | 'hook-manifest'
  | 'hook-visibility'
  | 'hook-with-secrets'
  | 'hook-active';

/** What the form sends. A box that is not ticked is not in `values`. */
export function bodyOf(values: Partial<Record<Field, string>>, events: string[]): object {
  const kind = kindOf(values['hook-kind']);
  return {
    url: (values['hook-url'] ?? '').trim(),
    name: (values['hook-name'] ?? '').trim(),
    events,
    branch_filter: (values['hook-branches'] ?? '').trim() || '*',
    kind: values['hook-kind'],
    ...(kind.isProgram && { content_type: values['hook-type'], method: values['hook-method'] }),
    ...(kind.target && { target: (values['hook-target'] ?? '').trim() }),
    ...(kind.hasThread && { thread: (values['hook-thread'] ?? '').trim() }),
    ...(kind.hasLogin && { login: (values['hook-login'] ?? '').trim() }),
    ...(kind.builds && {
      manifest: (values['hook-manifest'] ?? '').trim(),
      visibility: values['hook-visibility'],
      with_secrets: values['hook-with-secrets'] === 'on',
    }),
    is_active: values['hook-active'] === 'on',
    ...secretOf('secret', values['hook-secret'], values['hook-secret-drop']),
    ...secretOf('authorization', values['hook-authorization'], values['hook-authorization-drop']),
  };
}

/** Something new, nothing any more, or no word about it: then the server keeps what it has. */
function secretOf(name: 'secret' | 'authorization', text = '', drop?: string): object {
  if (text) return { [name]: text };
  return drop === 'on' ? { [name]: '' } : {};
}

/** Whether a secret is kept when the kind changes: the server takes it away with the form of a service. */
export const staysSigned = (before: string, after: string) =>
  before === after || (kindOf(before).isProgram === true && kindOf(after).isProgram === true);

/** Where a service needs something else. */
const PARTS: Partial<Record<string, Field>> = {
  chat: 'hook-target',
  room: 'hook-target',
  package: 'hook-target',
  thread: 'hook-thread',
  token: 'hook-secret',
  'bot-token': 'hook-secret',
  'no-secret': 'hook-secret',
  login: 'hook-login',
  manifest: 'hook-manifest',
  visibility: 'hook-visibility',
  address: 'hook-url',
};

const FIELDS: Partial<Record<string, Field>> = {
  'bad-webhook-url': 'hook-url',
  'webhook-internal': 'hook-url',
  'bad-webhook-name': 'hook-name',
  'bad-webhook-filter': 'hook-branches',
  'bad-webhook-secret': 'hook-secret',
  'bad-webhook-header': 'hook-authorization',
};

/** At which field something is wrong that the server refuses. */
export function wrongAt(error: ApiError): Wrong<Field> | undefined {
  const at =
    error.code === 'bad-webhook-part' ? PARTS[String(error.values.what)] : FIELDS[error.code ?? ''];
  return at && { at, text: error.message };
}

/** A new address takes the header with it, unless there is a new one. That should surprise nobody. */
export const losesHeader = (hook: Hook | undefined, values: Partial<Record<Field, string>>) =>
  hook !== undefined &&
  hook.has_authorization &&
  kindOf(values['hook-kind'] ?? hook.kind).isProgram === true &&
  (values['hook-url'] ?? '').trim() !== hook.url &&
  !values['hook-authorization'] &&
  values['hook-authorization-drop'] !== 'on';

/** JSON with a line for each value. What is no JSON stays as it is. */
export function readable(body: string): string {
  try {
    return JSON.stringify(JSON.parse(body), null, 2);
  } catch {
    return body;
  }
}

/** The lines of headers, as they went over the wire. */
export const headerLines = (headers: Record<string, string>) =>
  Object.entries(headers)
    .map(([name, value]) => `${name}: ${value}`)
    .join('\n');
