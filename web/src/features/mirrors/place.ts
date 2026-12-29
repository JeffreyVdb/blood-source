import type { ApiError } from '../../api/client';
import { change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { Mirror } from '../../api/shapes-mirrors';
import { repoAddress } from '../../app/addresses';
import type { Wrong } from '../../app/form';
import { ownRepoApi } from '../repository-settings/api';

/** Where the pages of mirrors are, and what the fields of their forms send. */

export const mirrorsAddress = (repo: Pick<Repo, 'owner' | 'name'>) =>
  `${repoAddress(repo)}/settings/mirrors`;

/** The one that a repository follows has an address without a number, so that any page can lead there. */
export const mirrorAddress = (
  repo: Pick<Repo, 'owner' | 'name'>,
  mirror: Pick<Mirror, 'id' | 'direction'>,
) => `${mirrorsAddress(repo)}/${mirror.direction === 'pull' ? 'pull' : mirror.id}`;

const api = (repo: Repo, rest = '') => `${ownRepoApi(repo)}/mirrors${rest}`;

/** Changes something about the mirrors of a repository. Its head and its first page show it too. */
export const changeMirror = (
  repo: Repo,
  method: 'POST' | 'PATCH' | 'DELETE',
  rest: string,
  body?: object,
) => change(method, api(repo, rest), body, { forget: [repoAddress(repo)] });

export const addMirror = (repo: Repo, body: object) =>
  change('POST', api(repo), body, {
    forget: [mirrorsAddress(repo)],
    read: (json) => (json as Mirror).id,
  });

/** What it is called in a list: the address without what every address has. */
export const shortAddress = (address: string) =>
  address.replace(/^\w+:\/\/([^@/]*@)?/, '').replace(/\.git$/, '');

/** How an address that somebody types signs in. Undefined until it is clear. */
export function waysIn(address: string): 'key' | 'password' | undefined {
  const text = address.trim();
  if (/^ssh:\/\//i.test(text)) return 'key';
  if (/^https?:\/\//i.test(text)) return 'password';
  return !text.includes('://') && /^[^/:]+@[^/:]+:./.test(text) ? 'key' : undefined;
}

export const isUnencrypted = (address: string) => /^http:\/\//i.test(address.trim());

/** As the server writes an address, to know whether it is the same one. */
function plain(address: string): string {
  const text = address.trim();
  const short = /^([^/:]+@[^/:]+):\/?(.+)$/.exec(text);
  const whole = short && !text.includes('://') ? `ssh://${short[1]}/${short[2]}` : text;
  if (!URL.canParse(whole)) return whole;
  const { protocol, username, host, pathname } = new URL(whole);
  const isSsh = protocol === 'ssh:';
  const who = isSsh ? `${username || 'git'}@` : '';
  return `${protocol}//${who}${host.toLowerCase().replace(isSsh ? /:22$/ : /$^/, '')}${pathname}`;
}

export const isSameAddress = (one: string, other: string) => plain(one) === plain(other);

/** The last part of an address, for the name of the new repository. */
export function nameFrom(address: string): string {
  const last = address.trim().replace(/\/+$/, '').split(/[/:]/).pop() ?? '';
  const isWhole = waysIn(address) !== undefined && /[^/:]+[/:][^/]/.test(address.trim());
  return isWhole ? last.replace(/\.git$/i, '').replace(/[^\w.-]+/g, '-') : '';
}

export type Field =
  | 'mirror-address'
  | 'mirror-login'
  | 'mirror-secret'
  | 'mirror-secret-drop'
  | 'mirror-interval'
  | 'mirror-branches'
  | 'mirror-on-push'
  | 'mirror-prune';
export type Values = Partial<Record<Field, string>>;

/** All about a new one that the repository is pushed to. */
export function newMirror(values: Values): object {
  const address = (values['mirror-address'] ?? '').trim();
  return {
    address,
    ...(waysIn(address) !== 'key' && {
      login: (values['mirror-login'] ?? '').trim(),
      secret: values['mirror-secret'] ?? '',
    }),
    interval: values['mirror-interval'],
    branch_filter: (values['mirror-branches'] ?? '').trim(),
    on_push: values['mirror-on-push'] === 'on',
  };
}

/**
 * Only what is another now: the server syncs at once after a change of the sign-in, and a secret that
 * is not mentioned stays.
 */
export function changesOf(mirror: Mirror, values: Values): object {
  const address = (values['mirror-address'] ?? '').trim();
  const [login, secret] = [(values['mirror-login'] ?? '').trim(), values['mirror-secret'] ?? ''];
  const hasMoved = !isSameAddress(address, mirror.address);
  const branches = (values['mirror-branches'] ?? '').trim();
  const [onPush, prune] = [values['mirror-on-push'] === 'on', values['mirror-prune'] === 'on'];
  const interval = values['mirror-interval'];
  return {
    ...(hasMoved && { address }),
    ...(waysIn(address) !== 'key' && {
      ...((hasMoved || login !== mirror.login) && { login }),
      ...(secret ? { secret } : values['mirror-secret-drop'] === 'on' && { secret: '' }),
    }),
    ...(interval !== undefined && interval !== mirror.interval && { interval }),
    ...(mirror.direction === 'push' && {
      ...(branches !== mirror.branch_filter && { branch_filter: branches }),
      ...(onPush !== mirror.on_push && { on_push: onPush }),
    }),
    ...(mirror.direction === 'pull' && prune !== mirror.prune && !mirror.is_once && { prune }),
  };
}

const FIELDS: Partial<Record<string, Field>> = {
  'bad-mirror-address': 'mirror-address',
  'mirror-address-with-sign-in': 'mirror-address',
  'mirror-here': 'mirror-address',
  'mirror-over-http': 'mirror-address',
  'mirror-password-needs-https': 'mirror-address',
  'bad-mirror-sign-in': 'mirror-login',
  'bad-mirror-interval': 'mirror-interval',
  'bad-mirror-filter': 'mirror-branches',
};

/** At which field something is wrong that the server refuses. */
export function wrongAt(error: ApiError): Wrong<Field> | undefined {
  const at = FIELDS[error.code ?? ''];
  return at && { at, text: error.message };
}
