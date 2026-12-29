import { lazy } from 'solid-js';
import * as t from '#texts/repository-settings';
import { HOOK_SECTIONS } from '../hooks/sections';
import { MIRROR_SECTIONS } from '../mirrors/sections';
import { RUNNER_SECTIONS, VALUE_SECTIONS } from '../actions/sections';
import { sectionPage, type Section } from '../settings/SettingsPage';

/**
 * The sections of the settings of a repository, in the order of the list beside them. The server has
 * the same list with who may see each, in server/src/web/page/repository_settings.blood, and a
 * link shows only when both know a section. docs/WEB.md says how to add one.
 */
export const SECTIONS: Section[] = [
  {
    name: 'general',
    words: t.general,
    title: t.generalTitle,
    component: sectionPage(lazy(() => import('./GeneralSection'))),
  },
  {
    name: 'issues',
    words: t.partsShort,
    title: t.issuesTitle,
    component: sectionPage(lazy(() => import('./IssuesSection'))),
  },
  {
    name: 'merging',
    words: t.merging,
    title: t.mergingTitle,
    component: sectionPage(lazy(() => import('./MergingSection'))),
  },
  {
    name: 'branches',
    words: t.branches,
    component: sectionPage(lazy(() => import('./BranchesSection'))),
  },
  {
    name: 'tags',
    words: t.tags,
    component: sectionPage(lazy(() => import('./TagsSection'))),
  },
  {
    name: 'people',
    words: t.people,
    component: sectionPage(lazy(() => import('./PeopleSection'))),
  },
  {
    name: 'wiki',
    words: t.wiki,
    component: sectionPage(lazy(() => import('./WikiSection'))),
  },
  {
    name: 'keys',
    words: t.deployKeys,
    component: sectionPage(lazy(() => import('./KeysSection'))),
  },
  ...MIRROR_SECTIONS,
  {
    name: 'large-files',
    words: t.largeFiles,
    component: sectionPage(lazy(() => import('./LargeFilesSection'))),
  },
  {
    name: 'actions',
    words: t.actions,
    component: sectionPage(lazy(() => import('./ActionsSection'))),
  },
  ...VALUE_SECTIONS,
  ...RUNNER_SECTIONS,
  ...HOOK_SECTIONS,
  {
    name: 'danger',
    words: t.danger,
    component: sectionPage(lazy(() => import('./DangerSection'))),
  },
];
