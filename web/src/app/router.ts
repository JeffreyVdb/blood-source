import { createRouter } from '@solidjs/router';
import { lazy } from 'solid-js';

/**
 * Every address of the interface. Pages load when somebody goes there.
 * The server never names its own routes like an owner: /api, /assets, /brand, /healthz, /readyz.
 */
export const Router = createRouter({
  routes: [
    { path: '/', component: lazy(() => import('../features/start/StartPage')) },
    { path: '*', component: lazy(() => import('../features/not-found/NotFoundPage')) },
  ],
});
