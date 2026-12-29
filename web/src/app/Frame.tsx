import { useIsRouting, useLocation, useNavigate } from '@solidjs/router';
import {
  createEffect,
  createSignal,
  Errored,
  lazy,
  Loading,
  onSettled,
  Show,
  type ParentProps,
} from 'solid-js';
import * as t from '#texts/common';
import mark from '../../../ui/brand/mark-on-scarlet.svg?no-inline';
import { askAgain } from '../api/page';
import { Icon } from '../design/Icon';
import { ahead } from '../design/ahead';
import { Toasts } from '../design/toast';
import { AccountMenu, CreateMenu } from './AccountMenu';
import { keyCaps, listenForKeys, useActions, type Action } from './actions';
import { checkPictures } from './avatars';
import { overlay, setOverlay } from './overlay';
import { navigated, PRODUCT } from './Page';
import { PageError } from './PageError';
import { SessionProvider } from './session';

const loadPalette = () => import('../features/palette/Palette');
const Palette = lazy(loadPalette);
const AppearanceDialog = lazy(() => import('./AppearanceDialog'));
const CodeFontDialog = lazy(() => import('./CodeFontDialog'));
const HelpSheet = lazy(() => import('../features/help/HelpSheet'));

/** What stays when the page changes: the skip link, the bar and the main region. */
export function Frame(props: ParentProps) {
  let main: HTMLElement | undefined;
  const location = useLocation();
  const navigate = useNavigate();
  const isRouting = useIsRouting();
  const [news, setNews] = createSignal('');

  // A browser moves to the top of a new page and reads it out. After a change of page
  // without a load we do that ourselves, at the heading of the page that has arrived. When only
  // the query changes, as from one page of a list to the next, the focus stays and a line says so.
  createEffect(
    () => ({ path: location.pathname, query: location.search }),
    (now, before) => {
      if (!before) return;
      navigated();
      checkPictures();
      // Whoever goes through a tree of files goes on there. It says itself which file it is at.
      const inTree = document.activeElement?.closest('[role=tree]');
      if (now.path !== before.path && !inTree) {
        (main?.querySelector<HTMLElement>('h1') ?? main)?.focus({ preventScroll: true });
      } else {
        setNews(t.pageChanged({ title: document.title }));
      }
    },
  );

  const perform = (action: Action) => (action.to ? navigate(action.to) : action.run?.());
  onSettled(() => {
    const stop = listenForKeys(perform);
    window.addEventListener('online', askAgain);
    // Start fetching the palette with the first half of its shortcut.
    const prepare = (event: KeyboardEvent) => {
      if (event.key === 'Control' || event.key === 'Meta') ahead(loadPalette);
    };
    window.addEventListener('keydown', prepare);
    return () => {
      stop();
      window.removeEventListener('online', askAgain);
      window.removeEventListener('keydown', prepare);
    };
  });
  useActions(() => [
    {
      words: t.search,
      group: t.everywhere,
      keys: 'mod+k',
      run: () => setOverlay('palette'),
      unlisted: true,
    },
    { words: t.exploreRepositories, group: t.goTo, icon: 'search', to: '/explore/repos' },
    {
      words: t.keyboardShortcuts,
      group: t.everywhere,
      icon: 'keyboard',
      keys: '?',
      run: () => setOverlay('help'),
    },
    {
      words: t.appearance,
      group: t.everywhere,
      icon: 'gear',
      run: () => setOverlay('appearance'),
      // In account settings the palette already has a link to this section.
      get unlisted() {
        return /^\/user\/settings(\/|$)/.test(location.pathname);
      },
    },
    { words: t.codeFont, group: t.everywhere, icon: 'gear', run: () => setOverlay('font') },
    { words: t.openSourceLicences, group: t.goTo, icon: 'licence', to: '/licences' },
  ]);

  return (
    <SessionProvider>
      <a
        class="skip button on-scarlet"
        href="#main"
        onClick={(event) => {
          event.preventDefault();
          main?.focus();
        }}
      >
        {t.skip}
      </a>
      <header class="bar on-scarlet">
        <a class="wordmark" href="/" aria-label={PRODUCT}>
          <img src={mark} alt="" width="34" height="34" />
          <span class="wordmark-words">{PRODUCT}</span>
        </a>
        <button
          class="bar-search"
          aria-label={t.goSomewhere}
          type="button"
          aria-keyshortcuts="Control+K Meta+K"
          onPointerEnter={() => ahead(loadPalette)}
          onFocus={() => ahead(loadPalette)}
          onClick={() => setOverlay('palette')}
        >
          <Icon name="search" />
          <span class="bar-search-words">{t.goSomewhere}</span>
          <kbd aria-hidden="true">{keyCaps('mod+k').join(' ')}</kbd>
        </button>
        <div class="bar-end">
          <a class="bar-link wide-words" href="/explore/repos">
            {t.explore}
          </a>
          <CreateMenu />
          <AccountMenu onHelp={() => setOverlay('help')} />
        </div>
      </header>
      <div class={['progress', { on: isRouting() }]} aria-hidden="true" />
      <main id="main" class="page" tabindex="-1" ref={(element) => (main = element)}>
        <Errored fallback={(error, retry) => <PageError error={error()} retry={retry} />}>
          <Loading fallback={<p class="muted late">{t.loadingPage}</p>}>{props.children}</Loading>
        </Errored>
      </main>
      <Loading fallback={null}>
        <Show when={overlay() === 'palette'}>
          <Palette onClose={() => setOverlay(undefined)} perform={perform} />
        </Show>
        <Show when={overlay() === 'appearance'}>
          <AppearanceDialog onClose={() => setOverlay(undefined)} />
        </Show>
        <Show when={overlay() === 'font'}>
          <CodeFontDialog onClose={() => setOverlay(undefined)} />
        </Show>
        <Show when={overlay() === 'help'}>
          <HelpSheet onClose={() => setOverlay(undefined)} />
        </Show>
      </Loading>
      <p class="sr" role="status">
        {news()}
      </p>
      <Toasts />
    </SessionProvider>
  );
}
