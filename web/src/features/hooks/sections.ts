import { lazy } from 'solid-js';
import * as t from '#texts/hooks';
import { sectionPage, type Section } from '../settings/SettingsPage';

/**
 * The pages of webhooks, for every list of sections that has them. The server puts them together
 * in server/src/web/page/hooks.blood.
 */
export const HOOK_SECTIONS: Section[] = [
  {
    name: 'hooks',
    words: t.webhooks,
    component: sectionPage(lazy(() => import('./HooksSection'))),
  },
  {
    name: 'hook-new',
    words: t.newWebhook,
    below: 'hooks',
    component: sectionPage(lazy(() => import('./NewHookSection'))),
  },
  {
    name: 'hook',
    words: t.webhook,
    below: 'hooks',
    component: sectionPage(lazy(() => import('./HookSection'))),
  },
  {
    name: 'hook-delivery',
    words: t.delivery,
    below: 'hooks',
    component: sectionPage(lazy(() => import('./DeliverySection'))),
  },
];
