import { render } from '@solidjs/web';
import { pageAddress, startInitialPage } from './api/page';
import { loadAppearance } from './app/appearance';
import { loadCodeFont } from './app/code-font';
import { Frame } from './app/Frame';
import { setDocumentLanguage } from './app/language';
import { Router } from './app/router';

/** Routes that do not load from `/api/blood-source/v1/page/...`. */
const NO_PAGE_DATA = new Set(['/user/login', '/invite', '/setup', '/licences', '/notifications']);

setDocumentLanguage();
loadAppearance();
loadCodeFont();
if (!NO_PAGE_DATA.has(window.location.pathname)) {
  startInitialPage(pageAddress(window.location.pathname, window.location.search));
}
const root = document.getElementById('app');
if (root) render(() => <Router>{Frame}</Router>, root);
