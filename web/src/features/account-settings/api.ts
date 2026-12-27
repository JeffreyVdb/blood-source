import type { Method } from '../../api/client';
import { BASE, change } from '../../api/page';

export const HERE = '/user/settings';

/** The address of an account that is one's own, or of an agent of one's own. */
export const accountApi = (name: string) => `${BASE}/accounts/${encodeURIComponent(name)}`;

/** Changes something that only the settings show. */
export const changeHere = (method: Method, path: string, body?: object) =>
  change(method, path, body, { forget: [HERE] });
