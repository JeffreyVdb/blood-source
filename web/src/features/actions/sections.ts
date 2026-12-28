import { lazy } from 'solid-js';
import * as runners from '#texts/runners';
import * as secrets from '#texts/secrets';
import { sectionPage, type Section } from '../settings/SettingsPage';

/**
 * Secrets and runners, for every list of sections that has them. The server puts them together in
 * server/src/web/page/shelves.blood.
 */
export const VALUE_SECTIONS: Section[] = [
  {
    name: 'secrets',
    words: secrets.title,
    component: sectionPage(lazy(() => import('../secrets/SecretsSection'))),
  },
];

export const RUNNER_SECTIONS: Section[] = [
  {
    name: 'runners',
    words: runners.title,
    component: sectionPage(lazy(() => import('../runners/RunnersSection'))),
  },
];
