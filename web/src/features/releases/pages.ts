/** Load the list of release pages only when a release address is followed. */
export const list = () => import('./ReleasesPage');
export const show = () => import('./ReleasePage');
export const write = () => import('./WriteReleasePage');
export const deleted = () => import('./DeletedReleasesPage');
