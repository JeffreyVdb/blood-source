import { lazy } from 'solid-js';
import * as t from '#texts/administration';
import { HOOK_SECTIONS } from '../hooks/sections';
import { sectionPage, type Section } from '../settings/SettingsPage';

/** The sections of the administration. The server has them in server/src/web/page/site.blood. */
export const SECTIONS: Section[] = [
  {
    name: 'people',
    words: t.people,
    component: sectionPage(lazy(() => import('./PeopleSection'))),
  },
  {
    name: 'person',
    words: t.account,
    below: 'people',
    component: sectionPage(lazy(() => import('./PersonSection'))),
  },
  {
    name: 'invitations',
    words: t.invitations,
    component: sectionPage(lazy(() => import('./InvitationsSection'))),
  },
  {
    name: 'repositories',
    words: t.repositories,
    component: sectionPage(lazy(() => import('./RepositoriesSection'))),
  },
  ...HOOK_SECTIONS,
  {
    name: 'tasks',
    words: t.backgroundWork,
    component: sectionPage(lazy(() => import('./TasksSection'))),
  },
  {
    name: 'server',
    words: t.server,
    component: sectionPage(lazy(() => import('./ServerSection'))),
  },
];
