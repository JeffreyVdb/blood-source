import { lazy } from 'solid-js';
import * as t from '#texts/mirrors';
import { sectionPage, type Section } from '../settings/SettingsPage';

const load = (name: keyof typeof import('./pages')) =>
  sectionPage<never>(lazy(() => import('./pages').then((pages) => ({ default: pages[name] }))));

/** The pages of mirrors in the settings of a repository: the list, a new one, and one of them. */
export const MIRROR_SECTIONS: Section[] = [
  {
    name: 'mirrors',
    words: t.mirrors,
    component: load('list'),
  },
  {
    name: 'mirror-new',
    words: t.newMirror,
    below: 'mirrors',
    component: load('add'),
  },
  {
    name: 'mirror',
    words: t.mirror,
    below: 'mirrors',
    component: load('one'),
  },
];
