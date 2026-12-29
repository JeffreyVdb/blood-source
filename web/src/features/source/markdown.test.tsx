import { render } from '@solidjs/web';
import { flush } from 'solid-js';
import { afterEach, describe, expect, it, vi } from 'vitest';

let currentHash = '';
vi.mock('@solidjs/router', () => ({
  useLocation: () => ({ pathname: '/ada/engine', search: '', hash: currentHash }),
}));

const copyText = vi.fn<(text: string) => Promise<boolean>>();
vi.mock('../../design/copy', () => ({ copyText }));

const { Markdown } = await import('./Markdown');

const SIG = 'a'.repeat(64);
const toBase64Url = (value: string) => {
  const bytes = new TextEncoder().encode(value);
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
};

function mount(html: string) {
  const place = document.createElement('div');
  document.body.append(place);
  const stop = render(() => <Markdown html={html} />, place);
  flush();
  return {
    place,
    unmount: () => {
      stop();
      place.remove();
    },
  };
}

afterEach(() => {
  currentHash = '';
  copyText.mockReset();
  vi.restoreAllMocks();
});

describe('Markdown', () => {
  it('decodes a broken proxied external image to a standalone link', async () => {
    const target = 'https://img.shields.io/badge/license-MIT-blue?style=flat+square';
    const src = `/api/blood-source/v1/image/${SIG}/${toBase64Url(target)}`;
    const view = mount(`<p><img src="${src}" alt="License: MIT"></p>`);
    try {
      const img = view.place.querySelector('img')!;
      img.dispatchEvent(new Event('error'));
      const link = view.place.querySelector('a.remote-image')!;
      expect(link.getAttribute('href')).toBe(target);
      expect(link.getAttribute('rel')).toBe('nofollow noopener noreferrer');
      expect(link.textContent).toBe('Image: License: MIT (can’t be shown)');
    } finally {
      view.unmount();
    }
  });

  it('keeps an outer link clickable when a proxied image inside it fails', () => {
    const src = `/api/blood-source/v1/image/${SIG}/${toBase64Url('https://example.org/badge.svg')}`;
    const view = mount(`<p><a href="LICENSE"><img src="${src}" alt="MIT"></a></p>`);
    try {
      view.place.querySelector('img')!.dispatchEvent(new Event('error'));
      const outer = view.place.querySelector('a')!;
      expect(outer.getAttribute('href')).toBe('LICENSE');
      const fallback = outer.querySelector('span.remote-image')!;
      expect(fallback.textContent).toBe('Image: MIT (can’t be shown)');
    } finally {
      view.unmount();
    }
  });

  it('falls back to /src/ when a local /media/ image fails and keeps /wiki/raw/ links', () => {
    const view = mount(
      '<p><img src="/ada/engine/media/branch/main/logo.png" alt="Logo"><img src="/ada/engine/wiki/raw/diagram.png" alt="Diagram"></p>',
    );
    try {
      const imgs = view.place.querySelectorAll('img');
      imgs[0]!.dispatchEvent(new Event('error'));
      imgs[1]!.dispatchEvent(new Event('error'));
      const links = view.place.querySelectorAll('a.remote-image');
      expect(links).toHaveLength(2);
      expect(links[0]!.getAttribute('href')).toBe('/ada/engine/src/branch/main/logo.png');
      expect(links[0]!.textContent).toBe('Image: Logo (can’t be shown)');
      expect(links[1]!.getAttribute('href')).toBe('/ada/engine/wiki/raw/diagram.png');
      expect(links[1]!.getAttribute('rel')).toBe('external');
      expect(links[1]!.textContent).toBe('Image: Diagram (can’t be shown)');
    } finally {
      view.unmount();
    }
  });

  it('adds a copy button only to highlighted code blocks and copies code text', async () => {
    copyText.mockResolvedValue(true);
    const view = mount(
      '<pre class="code"><code>fn main() {}\n</code></pre><pre class="plain">plain text</pre>',
    );
    try {
      await vi.waitFor(() => {
        expect(view.place.querySelectorAll('button.code-copy')).toHaveLength(1);
      });
      const buttons = view.place.querySelectorAll<HTMLButtonElement>('button.code-copy');
      expect(
        view.place.querySelector('pre.plain')!.parentElement?.classList.contains('code-block'),
      ).toBe(false);
      const button = buttons[0]!;
      expect(button.getAttribute('aria-label')).toBe('Copy code');
      button.click();
      await Promise.resolve();
      flush();
      expect(copyText).toHaveBeenCalledWith('fn main() {}\n');
      expect(button.dataset.state).toBe('copied');
      expect(button.querySelector('[role="status"]')!.textContent).toBe('Copied');
    } finally {
      view.unmount();
    }
  });

  it('scrolls to and focuses a heading matching #user-content-<hash>', async () => {
    currentHash = '#set-up';
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    const view = mount('<h2 id="user-content-set-up">Set up</h2>');
    try {
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
      const heading = view.place.querySelector('h2')!;
      expect(scrollIntoView).toHaveBeenCalledTimes(1);
      expect(document.activeElement).toBe(heading);
    } finally {
      view.unmount();
    }
  });
});
