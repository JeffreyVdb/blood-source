import { createRouter } from '@solidjs/router';
import { lazy } from 'solid-js';

/**
 * Every address of the interface. Pages load when somebody goes there.
 * The first part of each has to be in `reserved()` of server/src/names/names.blood, so that no
 * account can have it for a name. A test compares them.
 */
export const Router = createRouter({
  routes: [
    { path: '/', component: lazy(() => import('../features/start/StartPage')) },
    { path: '/user/login', component: lazy(() => import('../features/sign-in/SignInPage')) },
    { path: '/invite', component: lazy(() => import('../features/invite/InvitePage')) },
    { path: '*', component: lazy(() => import('../features/not-found/NotFoundPage')) },
  ],
});
