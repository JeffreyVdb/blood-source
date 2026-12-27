import { render } from '@solidjs/web';
import { Frame } from './app/Frame';
import { setDocumentLanguage } from './app/language';
import { Router } from './app/router';

setDocumentLanguage();
const root = document.getElementById('app');
if (root) render(() => <Router>{Frame}</Router>, root);
