import { lazy, Match, Switch } from 'solid-js';
import * as common from '#texts/common';
import * as hooks from '#texts/hooks';
import * as runners from '#texts/runners';
import * as secrets from '#texts/secrets';
import * as t from '#texts/organisation-settings';
import * as settingsTexts from '#texts/settings';
import * as teams from '#texts/teams';
import type { OrganisationSettingsData } from '../../api/shapes-people';
import { accountAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { TextShape } from '../../design/Shape';
import { Tabs } from '../../design/Tabs';
import { RUNNER_SECTIONS, VALUE_SECTIONS } from '../actions/sections';
import { HOOK_SECTIONS } from '../hooks/sections';
import { AccountPicture } from '../settings/AccountPicture';
import { AskBeforeLeaving, Part } from '../settings/parts';
import { Danger } from './Danger';
import { Deleted } from './Deleted';
import { MembersSettings } from './MembersSettings';
import { Profile } from './Profile';
import './settings.css';

const Teams = lazy(() => import('./Teams'));
const Labels = lazy(() => import('./Labels'));

const SECTIONS = [
  { section: 'profile', words: t.profile, to: '' },
  { section: 'members', words: t.members, to: '/members' },
  { section: 'teams', words: teams.teams, to: '/teams' },
  { section: 'labels', words: t.labels, to: '/labels' },
  { section: 'secrets', words: secrets.title, to: '/secrets' },
  { section: 'runners', words: runners.title, to: '/runners' },
  { section: 'hooks', words: hooks.webhooks, to: '/hooks' },
  { section: 'deleted', words: t.deleted, to: '/deleted' },
  { section: 'danger', words: t.danger, to: '/danger' },
] as const;

/** The page that other settings have too, if the answer is about one: webhooks, secrets and runners. */
const sharedSection = (data: OrganisationSettingsData) =>
  [...VALUE_SECTIONS, ...RUNNER_SECTIONS, ...HOOK_SECTIONS].find(
    ({ name }) => name === data.section,
  );

/** `/org/{org}/settings` and what is below it, for owners. */
export default function OrganisationSettingsPage() {
  const page = usePage<OrganisationSettingsData>();
  return (
    <Answered page={page()} waiting={<TextShape title={common.settings} />}>
      {(data) => (
        <Page title={t.title({ name: data().account.name })} heading="hidden">
          <p class="settings-of">
            <a class="address" href={accountAddress(data().account.name)}>
              {data().account.name}
            </a>
            <span class="crumb-slash">/</span>
            {common.settings}
          </p>
          <Tabs
            label={t.title({ name: data().account.name })}
            tabs={SECTIONS.map(({ section, words, to }) => ({
              words,
              to: `/org/${encodeURIComponent(data().account.name)}/settings${to}`,
              current:
                (data().teams ? 'teams' : (sharedSection(data())?.below ?? data().section)) ===
                section,
            }))}
          />
          <Switch>
            <Match when={data().section === 'profile'}>
              <Profile account={data().account} />
              <Part title={settingsTexts.picture} about={t.pictureAbout}>
                <AccountPicture
                  account={data().account.name}
                  name={data().account.full_name}
                  api={`/api/v1/orgs/${encodeURIComponent(data().account.name)}`}
                />
              </Part>
            </Match>
            <Match when={data().members}>
              {(members) => <MembersSettings data={data()} members={members()} />}
            </Match>
            <Match when={data().teams}>
              {(view) => <Teams organisation={data().account.name} view={view()} />}
            </Match>
            <Match when={data().labels}>
              {(labels) => <Labels organisation={data().account.name} labels={labels()} />}
            </Match>
            <Match when={sharedSection(data())} keyed>
              {(section) => <section.component data={data() as never} />}
            </Match>
            <Match when={data().deleted}>
              {(deleted) => <Deleted organisation={data().account.name} deleted={deleted()} />}
            </Match>
            <Match when={data().section === 'danger'}>
              <Danger data={data()} />
            </Match>
          </Switch>
          <AskBeforeLeaving />
        </Page>
      )}
    </Answered>
  );
}
