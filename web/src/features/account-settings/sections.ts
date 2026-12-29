import { lazy } from 'solid-js';
import * as t from '#texts/account-settings';
import * as common from '#texts/common';
import * as settings from '#texts/settings';
import { RUNNER_SECTIONS, VALUE_SECTIONS } from '../actions/sections';
import { HOOK_SECTIONS } from '../hooks/sections';
import { sectionPage, type Section } from '../settings/SettingsPage';

/** The sections of one's own settings. The server has them in server/src/web/page/own.blood. */
export const SECTIONS: Section[] = [
  {
    name: 'profile',
    words: t.profile,
    component: sectionPage(lazy(() => import('./ProfileSection'))),
  },
  {
    name: 'appearance',
    words: common.appearance,
    component: sectionPage(lazy(() => import('./Appearance'))),
  },
  {
    name: 'emails',
    words: settings.emailAddresses,
    component: sectionPage(lazy(() => import('./EmailsSection'))),
  },
  {
    name: 'sign-in',
    words: t.signIn,
    component: sectionPage(lazy(() => import('./SignInSection'))),
  },
  {
    name: 'keys',
    words: t.keys,
    component: sectionPage(lazy(() => import('./KeysSection'))),
  },
  {
    name: 'tokens',
    words: t.tokens,
    component: sectionPage(lazy(() => import('./TokensSection'))),
  },
  {
    name: 'agents',
    words: settings.agents,
    component: sectionPage(lazy(() => import('./AgentsSection'))),
  },
  {
    name: 'agent',
    words: t.oneAgent,
    below: 'agents',
    component: sectionPage(lazy(() => import('./AgentSection'))),
  },
  ...VALUE_SECTIONS,
  ...RUNNER_SECTIONS,
  ...HOOK_SECTIONS,
  {
    name: 'deleted',
    words: t.deleted,
    component: sectionPage(lazy(() => import('./DeletedSection'))),
  },
];
