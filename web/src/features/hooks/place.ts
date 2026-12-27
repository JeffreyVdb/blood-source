import * as t from '#texts/hooks';
import { BASE } from '../../api/page';
import type { Hook, HooksData } from '../../api/shapes-hooks';
import { repoAddress } from '../../app/addresses';

/** Where webhooks are: those of a repository, an organisation, a person or the server. */
export interface Place {
  /** The address of their list. */
  here: string;
  /** The same in the API. */
  api: string;
  /** Of what they hear, in a sentence. */
  about: string;
  /** An archived repository only shows them. */
  isArchived: boolean;
}

export function placeOf(data: HooksData): Place {
  switch (data.page) {
    case 'settings': {
      const address = repoAddress(data.repo);
      return {
        here: `${address}/settings/hooks`,
        api: `${BASE}/repos${address}/hooks`,
        about: t.aboutRepository,
        isArchived: data.repo.archived,
      };
    }
    case 'organisation-settings': {
      const name = encodeURIComponent(data.account.name);
      return {
        here: `/org/${name}/settings/hooks`,
        api: `${BASE}/organisations/${name}/hooks`,
        about: t.aboutOrganisation,
        isArchived: false,
      };
    }
    case 'account-settings':
      return {
        here: '/user/settings/hooks',
        api: `${BASE}/user/hooks`,
        about: t.aboutAccount,
        isArchived: false,
      };
    case 'admin':
      return {
        here: '/admin/hooks',
        api: `${BASE}/admin/hooks`,
        about: t.aboutServer,
        isArchived: false,
      };
  }
}

export const hookAddress = (place: Place, hook: Pick<Hook, 'id'>) => `${place.here}/${hook.id}`;

export const deliveryAddress = (place: Place, hook: Pick<Hook, 'id'>, uuid: string) =>
  `${hookAddress(place, hook)}/deliveries/${encodeURIComponent(uuid)}`;

/** What a webhook is called: its name, or else the host that it leads to. */
export function nameOf(hook: Pick<Hook, 'name' | 'url'>): string {
  if (hook.name) return hook.name;
  return URL.canParse(hook.url) ? new URL(hook.url).host : hook.url;
}
