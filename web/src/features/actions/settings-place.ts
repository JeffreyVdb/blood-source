import { BASE } from '../../api/page';
import type { SettingsOf } from '../../api/shapes-actions';
import { repoAddress } from '../../app/addresses';

/** The settings of a repository, an organisation, a person or the server, and where they are in the APIs. */
export interface Place {
  kind: SettingsOf['page'];
  /** The address of these settings, without a section. */
  here: string;
  /** Secrets and variables, in the API of Forgejo. The server itself has none. */
  values: string;
  /** Runners, in our own. */
  runners: string;
}

export function placeOf(data: SettingsOf): Place {
  const kind = data.page;
  switch (data.page) {
    case 'settings': {
      const address = repoAddress(data.repo);
      return {
        kind,
        here: `${address}/settings`,
        values: `/api/v1/repos${address}/actions`,
        runners: `${BASE}/repos${address}/runners`,
      };
    }
    case 'organisation-settings': {
      const name = encodeURIComponent(data.account.name);
      return {
        kind,
        here: `/org/${name}/settings`,
        values: `/api/v1/orgs/${name}/actions`,
        runners: `${BASE}/organisations/${name}/runners`,
      };
    }
    case 'account-settings':
      return {
        kind,
        here: '/user/settings',
        values: '/api/v1/user/actions',
        runners: `${BASE}/user/runners`,
      };
    case 'admin':
      return { kind, here: '/admin', values: '', runners: `${BASE}/admin/runners` };
  }
}
