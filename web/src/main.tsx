import { render } from '@solidjs/web';
import { loadCodeFont } from './app/code-font';
import { Frame } from './app/Frame';
import { setDocumentLanguage } from './app/language';
import { Router } from './app/router';

setDocumentLanguage();
loadCodeFont();
const root = document.getElementById('app');
if (root) render(() => <Router>{Frame}</Router>, root);
