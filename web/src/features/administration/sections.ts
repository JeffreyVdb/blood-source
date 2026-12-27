import { lazy } from 'solid-js';
import { sectionPage, type Section } from '../settings/SettingsPage';

/** The sections of the administration. The server has them in server/src/web/page/site.blood. */
export const SECTIONS: Section[] = [
  {
    name: 'people',
    words: 'People and agents',
    component: sectionPage(lazy(() => import('./PeopleSection'))),
  },
  {
    name: 'person',
    words: 'Account',
    below: 'people',
    component: sectionPage(lazy(() => import('./PersonSection'))),
  },
  {
    name: 'invitations',
    words: 'Invitations',
    component: sectionPage(lazy(() => import('./InvitationsSection'))),
  },
  {
    name: 'repositories',
    words: 'Repositories',
    component: sectionPage(lazy(() => import('./RepositoriesSection'))),
  },
  {
    name: 'server',
    words: 'Server',
    component: sectionPage(lazy(() => import('./ServerSection'))),
  },
];
