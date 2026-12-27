import * as t from '#texts/account-settings';
import { list } from '../../app/language';

/** What a token may do, in the words of Forgejo's API and in plain ones. */
export interface Area {
  name: string;
  words: string;
  about: string;
}

export const AREAS: Area[] = [
  {
    name: 'repository',
    words: t.repositories,
    about: t.repositoriesAbout,
  },
  { name: 'user', words: t.yourAccount, about: t.yourAccountAbout },
  { name: 'organization', words: t.organisations, about: t.organisationsAbout },
];

export const ADMIN: Area = {
  name: 'admin',
  words: t.administration,
  about: t.administrationAbout,
};

/** Forgejo's names for what this server does not have yet. Programs may ask for them. */
export const UNUSED: Area[] = [
  { name: 'issue', words: t.issues, about: '' },
  { name: 'notification', words: t.notifications, about: '' },
  { name: 'package', words: t.packages, about: '' },
  { name: 'misc', words: t.misc, about: '' },
  { name: 'activitypub', words: t.activitypub, about: '' },
];

const ALL = [...AREAS, ADMIN, ...UNUSED];

/** `['write:repository']` → 'Repositories: read and write'. */
export function scopesInWords(scopes: string[]): string {
  if (scopes.includes('all')) return t.scopeAll;
  return list(
    scopes.map((scope) => {
      const [access, name] = scope.split(':');
      const part = ALL.find((area) => area.name === name)?.words ?? scope;
      return access === 'write' ? t.scopeWrite({ part }) : t.scopeRead({ part });
    }),
  );
}
