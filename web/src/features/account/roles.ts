import type { Role } from '../../api/shapes-people';

export const ROLE_WORDS: Record<Role, string> = {
  owner: 'Owner',
  writer: 'Writer',
  reader: 'Reader',
};

/** What each role in an organisation may do, for where one chooses. */
export const ROLES: { value: Role; words: string; hint: string }[] = [
  {
    value: 'reader',
    words: 'Reader',
    hint: 'Sees and clones all repositories of the organisation, private ones too.',
  },
  {
    value: 'writer',
    words: 'Writer',
    hint: 'Also pushes to them, and creates new ones.',
  },
  {
    value: 'owner',
    words: 'Owner',
    hint: 'Also changes the settings of every repository, the members and the organisation, and can delete all of it.',
  },
];
