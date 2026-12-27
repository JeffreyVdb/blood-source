import { lazy, Match, Switch } from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/organisation-settings';
import type { OrganisationSettingsData } from '../../api/shapes-people';
import { accountAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { TextShape } from '../../design/Shape';
import { Tabs } from '../../design/Tabs';
import { Danger } from './Danger';
import { Deleted } from './Deleted';
import { MembersSettings } from './MembersSettings';
import { Profile } from './Profile';
import './settings.css';

const Labels = lazy(() => import('./Labels'));

const SECTIONS = [
  { section: 'profile', words: t.profile, to: '' },
  { section: 'members', words: t.members, to: '/members' },
  { section: 'labels', words: t.labels, to: '/labels' },
  { section: 'deleted', words: t.deleted, to: '/deleted' },
  { section: 'danger', words: t.danger, to: '/danger' },
] as const;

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
              current: data().section === section,
            }))}
          />
          <Switch>
            <Match when={data().section === 'profile'}>
              <Profile account={data().account} />
            </Match>
            <Match when={data().members}>
              {(members) => <MembersSettings data={data()} members={members()} />}
            </Match>
            <Match when={data().labels}>
              {(labels) => <Labels organisation={data().account.name} labels={labels()} />}
            </Match>
            <Match when={data().deleted}>
              {(deleted) => <Deleted organisation={data().account.name} deleted={deleted()} />}
            </Match>
            <Match when={data().section === 'danger'}>
              <Danger data={data()} />
            </Match>
          </Switch>
        </Page>
      )}
    </Answered>
  );
}
