import { lazy } from 'solid-js';
import { sectionPage, type Section } from '../settings/SettingsPage';

/** The sections of one's own settings. The server has them in server/src/web/page/own.blood. */
export const SECTIONS: Section[] = [
  {
    name: 'profile',
    words: 'Profile',
    component: sectionPage(lazy(() => import('./ProfileSection'))),
  },
  {
    name: 'emails',
    words: 'Email addresses',
    component: sectionPage(lazy(() => import('./EmailsSection'))),
  },
  {
    name: 'sign-in',
    words: 'Signing in',
    component: sectionPage(lazy(() => import('./SignInSection'))),
  },
  {
    name: 'keys',
    words: 'SSH keys',
    component: sectionPage(lazy(() => import('./KeysSection'))),
  },
  {
    name: 'tokens',
    words: 'Access tokens',
    component: sectionPage(lazy(() => import('./TokensSection'))),
  },
  {
    name: 'agents',
    words: 'Agents',
    component: sectionPage(lazy(() => import('./AgentsSection'))),
  },
  {
    name: 'agent',
    words: 'Agent',
    below: 'agents',
    component: sectionPage(lazy(() => import('./AgentSection'))),
  },
  {
    name: 'deleted',
    words: 'Deleted repositories',
    component: sectionPage(lazy(() => import('./DeletedSection'))),
  },
];
