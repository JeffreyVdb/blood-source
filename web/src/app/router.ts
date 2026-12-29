import { createRouter, intentPreload } from '@solidjs/router';
import { lazy } from 'solid-js';
import { fetchForRoute } from './use-page';

type Load = Parameters<typeof lazy>[0];

/** A page with an answer of its own from the server. Pointing at a link to it fetches both. */
const page = (path: string, load: Load) => ({
  path,
  component: lazy(load),
  preload: fetchForRoute,
});

const loadAdministration = () => import('../features/administration/AdministrationPage');
const loadSource = () => import('../features/source/SourcePage');
const loadBoard = () => import('../features/board/BoardPage');
const loadIssues = () => import('../features/issues/IssuesPage');
const loadFollowers = () => import('../features/following/FollowersPage');
const loadWiki = () => import('../features/wiki/WikiPage');
const releasePage = (name: keyof typeof import('../features/releases/pages')) => () =>
  import('../features/releases/pages').then((pages) => pages[name]());
const actionsPage = (name: keyof typeof import('../features/actions/pages')) => () =>
  import('../features/actions/pages').then((pages) => pages[name]());
const loadCommits = () => import('../features/commits/CommitsPage');
const NotFound = lazy(() => import('../features/not-found/NotFoundPage'));

/** Below `/{owner}/{repo}`. They have the head of the repository around them. */
const REPOSITORY = [
  page('/', () => import('../features/source/HomePage')),
  page('/src/:kind/*rest', loadSource),
  page('/commits/:kind/*rest', loadCommits),
  page('/graph', loadCommits),
  page('/blame/:kind/*rest', () => import('../features/blame/BlamePage')),
  page('/commit/:id', () => import('../features/commit/CommitPage')),
  page('/compare/*range', () => import('../features/compare/ComparePage')),
  page('/branches', () => import('../features/branches/BranchesPage')),
  page('/board', loadBoard),
  // Forgejo's address of the board. The server leads from there to ours.
  page('/projects/*rest', loadBoard),
  page('/tags', () => import('../features/tags/TagsPage')),
  page('/releases', releasePage('list')),
  page('/releases/new', releasePage('write')),
  page('/releases/deleted', releasePage('deleted')),
  page('/releases/tag/*tag', releasePage('show')),
  page('/releases/edit/*tag', releasePage('write')),
  page('/issues', loadIssues),
  page('/issues/new', () => import('../features/issues/NewIssuePage')),
  page('/issues/deleted', () => import('../features/issues/DeletedIssuesPage')),
  page('/issues/:number', () => import('../features/issues/IssuePage')),
  page('/pulls', () => import('../features/merges/MergesPage')),
  page('/pulls/new', () => import('../features/merges/NewMergePage')),
  page('/pulls/:number', () => import('../features/merges/MergePage')),
  page('/pulls/:number/commits', () => import('../features/merges/MergeCommitsPage')),
  page('/pulls/:number/files', () => import('../features/merges/MergeFilesPage')),
  page('/actions', actionsPage('actions')),
  page('/actions/workflows', actionsPage('workflows')),
  page('/actions/runs/:number', actionsPage('run')),
  page('/actions/runs/:number/jobs/:place', actionsPage('job')),
  page('/labels', () => import('../features/issues/LabelsPage')),
  page('/milestones', () => import('../features/issues/MilestonesPage')),
  page('/wiki', loadWiki),
  page('/wiki/*rest', loadWiki),
  page('/stars', loadFollowers),
  page('/watchers', loadFollowers),
  page('/generate', () => import('../features/new-repository/FromTemplatePage')),
  page('/licence', () => import('../features/licence/LicencePage')),
  page(
    '/settings/*section',
    () => import('../features/repository-settings/RepositorySettingsPage'),
  ),
  { path: '*', component: NotFound },
];

/**
 * Every address of the interface. Each page is a chunk of its own that loads when somebody goes
 * there. The first part of each has to be in `reserved()` of server/src/names/names.blood, so
 * that no account can have it for a name. A test compares them.
 */
export const ROUTES = [
  page('/', () => import('../features/start/StartPage')),
  { path: '/user/login', component: lazy(() => import('../features/sign-in/SignInPage')) },
  { path: '/invite', component: lazy(() => import('../features/invite/InvitePage')) },
  { path: '/setup', component: lazy(() => import('../features/setup/SetupPage')) },
  page('/user/settings/*section', () => import('../features/account-settings/AccountSettingsPage')),
  // Not `/admin/*section`: a rest counts for less than the two names of a repository.
  page('/admin', loadAdministration),
  page('/admin/:section', loadAdministration),
  page('/admin/people/:name', loadAdministration),
  page('/admin/hooks/:hook', loadAdministration),
  page('/admin/hooks/:hook/deliveries/:uuid', loadAdministration),
  page('/explore/:what', () => import('../features/explore/ExplorePage')),
  { path: '/licences', component: lazy(() => import('../features/licences/LicencesPage')) },
  page('/repo/create', () => import('../features/new-repository/NewRepositoryPage')),
  page('/repo/migrate', () => import('../features/new-repository/ImportPage')),
  page('/org/create', () => import('../features/new-organisation/NewOrganisationPage')),
  page(
    '/org/:org/settings/*section',
    () => import('../features/organisation-settings/OrganisationSettingsPage'),
  ),
  page('/issues', () => import('../features/issues/AllIssuesPage')),
  page('/pulls', () => import('../features/merges/AllMergesPage')),
  {
    path: '/notifications',
    component: lazy(() => import('../features/notifications/NotificationsPage')),
  },
  page('/user/waiting', () => import('../features/merges/WaitingPage')),
  page('/:name', () => import('../features/account/AccountPage')),
  {
    path: '/:owner/:repo',
    component: lazy(() => import('../features/repository/RepoFrame')),
    children: REPOSITORY,
  },
  { path: '*', component: NotFound },
];

export const Router = createRouter({
  routes: ROUTES,
  // A pointer that only passes by asks for nothing.
  preloadLinks: intentPreload({ delay: 60 }),
});
