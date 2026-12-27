import { render } from '@solidjs/web';
import { Frame } from './app/Frame';
import { Router } from './app/router';

const root = document.getElementById('app');
if (root) render(() => <Router>{Frame}</Router>, root);
