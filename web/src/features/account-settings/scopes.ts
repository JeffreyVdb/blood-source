/** What a token may do, in the words of Forgejo's API and in plain ones. */
export interface Area {
  name: string;
  words: string;
  about: string;
}

export const AREAS: Area[] = [
  {
    name: 'repository',
    words: 'Repositories',
    about: 'Their files, history and settings, over Git and the API',
  },
  { name: 'user', words: 'Your account', about: 'Its profile and its email addresses' },
  { name: 'organization', words: 'Organisations', about: 'Those you belong to, and their members' },
];

export const ADMIN: Area = {
  name: 'admin',
  words: 'Administration',
  about: 'Everything an administrator can do for others',
};

/** Forgejo's names for what this server does not have yet. Programs may ask for them. */
export const UNUSED: Area[] = [
  { name: 'issue', words: 'Issues and merge requests', about: '' },
  { name: 'notification', words: 'Notifications', about: '' },
  { name: 'package', words: 'Packages', about: '' },
  { name: 'misc', words: 'Other things', about: '' },
  { name: 'activitypub', words: 'ActivityPub', about: '' },
];

const ALL = [...AREAS, ADMIN, ...UNUSED];

/** `['write:repository']` → 'Repositories: read and write'. */
export function scopesInWords(scopes: string[]): string {
  if (scopes.includes('all')) return 'Everything: read and write';
  return scopes
    .map((scope) => {
      const [access, name] = scope.split(':');
      const area = ALL.find((area) => area.name === name)?.words ?? scope;
      return `${area}: ${access === 'write' ? 'read and write' : 'read'}`;
    })
    .join(', ');
}
