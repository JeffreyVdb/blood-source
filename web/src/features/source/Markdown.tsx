import { useLocation } from '@solidjs/router';
import * as copyTexts from '#texts/copy';
import * as t from '#texts/source';
import { createEffect, Show } from 'solid-js';
import icons from '../../../../ui/icons.svg?no-inline';
import type { Point, Repo } from '../../api/shapes';
import type { Image, Readme as ReadmeData } from '../../api/shapes-source';
import { encodePath, repoAddress } from '../../app/addresses';
import { copyText } from '../../design/copy';
import { Icon } from '../../design/Icon';
import { Rendered } from '../../design/Rendered';

/** Files as they are come from the server, not from a page of the interface. */
const FILES = /^\/([^/]+\/[^/]+\/(raw|media|archive)|attachments)\//;
/** Signed same-origin proxy path for external images in rendered Markdown. */
const PROXIED_IMAGE = /^\/api\/blood-source\/v1\/image\/[0-9a-f]{64}\/([A-Za-z0-9_-]+)$/;
/** The server puts this before the name of every heading, so that none is taken for one of ours. */
const PREFIX = 'user-content-';
const SVG_NS = 'http://www.w3.org/2000/svg';
const COPIED_MS = 2000;

/**
 * Markdown with links that work: to its headings, to other pages here, and to files. Its images
 * load when they come near the screen, and those in `images` have their place from the start.
 */
export function Markdown(props: { html: string; images?: Image[] }) {
  const location = useLocation();
  let box: HTMLElement | undefined;
  createEffect(
    () => props.html,
    () => {
      if (!box) return;
      for (const link of box.querySelectorAll('a'))
        if (FILES.test(link.getAttribute('href') ?? '')) link.rel = 'external';
      return addCopyButtons(box);
    },
  );
  // Before the page is drawn, so nothing moves.
  createEffect(
    () => ({ html: props.html, images: props.images ?? [] }),
    ({ images }) => {
      if (!box) return;
      prepare(box, images);
      return reachable(box);
    },
  );
  // Also when the page comes after the address: the text was not there when the browser looked.
  createEffect(
    () => (props.html ? location.hash : ''),
    (hash) => {
      const frame = requestAnimationFrame(() => box && hash && goTo(box, hash));
      return () => cancelAnimationFrame(frame);
    },
  );
  return (
    <div
      class="markdown"
      ref={(element) => {
        box = element;
        // Errors of images don't bubble, but they can be caught on their way down.
        element.addEventListener(
          'error',
          ({ target }) => {
            if (target instanceof HTMLImageElement) putLink(target, BROKEN);
          },
          true,
        );
      }}
    >
      <Rendered html={props.html} />
    </div>
  );
}

function prepare(box: HTMLElement, images: Image[]) {
  const known = new Map(images.map((image) => [image.src, image]));
  for (const img of box.querySelectorAll('img')) {
    img.decoding = 'async';
    const image = known.get(img.getAttribute('src') ?? '');
    if (!image) continue;
    const { width, height, pointer } = image;
    if (pointer) putLink(img, IN_LFS);
    else if (width && height) {
      // Whoever wrote a size meant it. The shape is enough to keep the place then.
      if (!img.hasAttribute('width') && !img.hasAttribute('height')) {
        img.width = width;
        img.height = height;
      } else {
        img.style.setProperty('aspect-ratio', `${width} / ${height}`);
      }
    }
  }
}

/** Code that is wider than the page scrolls. Those without a mouse have to get there with Tab. */
function reachable(box: HTMLElement): (() => void) | undefined {
  if (typeof ResizeObserver === 'undefined') return undefined;
  const observer = new ResizeObserver((all) => {
    for (const { target } of all) {
      if (target.scrollWidth > target.clientWidth) target.setAttribute('tabindex', '0');
      else target.removeAttribute('tabindex');
    }
  });
  for (const pre of box.querySelectorAll('pre')) observer.observe(pre);
  return () => observer.disconnect();
}

interface Why {
  about: (v: { alt: string }) => string;
  withoutWords: string;
}
const BROKEN: Why = { about: t.imageBroken, withoutWords: t.imageBrokenWithoutWords };
const IN_LFS: Why = { about: t.imageInLfs, withoutWords: t.imageInLfsWithoutWords };

function iconUse(name: string): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('class', 'icon');
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS(SVG_NS, 'use');
  use.setAttribute('href', `${icons}#${name}`);
  svg.append(use);
  return svg;
}

/** Gives each highlighted code block a button to copy its text. */
function addCopyButtons(box: HTMLElement): () => void {
  const timers = new Set<ReturnType<typeof setTimeout>>();
  for (const pre of box.querySelectorAll('pre.code')) {
    if (pre.parentElement?.classList.contains('code-block')) continue;
    const wrap = document.createElement('div');
    wrap.className = 'code-block';
    pre.replaceWith(wrap);
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'icon-button code-copy';
    button.setAttribute('aria-label', t.copyCode);
    button.title = t.copyCode;
    const status = document.createElement('span');
    status.className = 'sr';
    status.setAttribute('role', 'status');
    button.append(iconUse('copy'), status);
    let timer: ReturnType<typeof setTimeout> | undefined;
    button.addEventListener('click', async () => {
      const ok = await copyText((pre.querySelector('code') ?? pre).textContent ?? '');
      button.dataset.state = ok ? 'copied' : 'failed';
      button.firstElementChild?.replaceWith(iconUse(ok ? 'check' : 'close'));
      status.textContent = ok ? copyTexts.copied : copyTexts.notCopied;
      if (timer !== undefined) {
        clearTimeout(timer);
        timers.delete(timer);
      }
      timer = setTimeout(() => {
        if (timer !== undefined) timers.delete(timer);
        timer = undefined;
        delete button.dataset.state;
        button.firstElementChild?.replaceWith(iconUse('copy'));
        status.textContent = '';
      }, COPIED_MS);
      timers.add(timer);
    });
    wrap.append(pre, button);
  }
  return () => {
    for (const timer of timers) clearTimeout(timer);
    timers.clear();
  };
}

function decodeProxiedImage(src: string): string | undefined {
  const encoded = PROXIED_IMAGE.exec(src)?.[1];
  if (!encoded) return undefined;
  try {
    const base64 = encoded.replace(/-/g, '+').replace(/_/g, '/');
    const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4);
    const binary = atob(padded);
    const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0));
    const url = new TextDecoder().decode(bytes);
    return /^https?:\/\//i.test(url) ? url : undefined;
  } catch {
    return undefined;
  }
}

/** In place of an image that there is none of: what it was, and the way to its file. */
function putLink(img: HTMLImageElement, why: Why) {
  const src = img.getAttribute('src') ?? '';
  const inLink = img.closest('a') !== null;
  const words = document.createElement(inLink ? 'span' : 'a');
  words.className = 'remote-image';
  words.textContent = img.alt ? why.about({ alt: img.alt }) : why.withoutWords;
  if (words instanceof HTMLAnchorElement) {
    const external = decodeProxiedImage(src);
    if (external) {
      words.href = external;
      words.rel = 'nofollow noopener noreferrer';
    } else {
      const [, before, rest] = /^(\/[^/]+\/[^/]+\/)media(\/.*)$/.exec(src) ?? [];
      if (before && rest) words.href = `${before}src${rest}`;
    }
  }
  img.replaceWith(words);
}

function goTo(box: HTMLElement, hash: string) {
  const name = nameIn(hash);
  const all = [...box.querySelectorAll<HTMLElement>('[id]')];
  const found =
    all.find((element) => element.id === name) ??
    all.find((element) => element.id === PREFIX + name) ??
    all.find((element) => element.id === PREFIX + name.toLowerCase());
  if (!found) return;
  found.scrollIntoView();
  // The Tab key goes on from here, and a screen reader reads on.
  if (found.tabIndex < 0) found.tabIndex = -1;
  found.focus({ preventScroll: true });
}

function nameIn(hash: string): string {
  try {
    return decodeURIComponent(hash.replace(/^#/, ''));
  } catch {
    return '';
  }
}

/** The README of a directory, right below its files. */
export function Readme(props: { repo: Repo; point: Point; readme: ReadmeData | null }) {
  return (
    <Show when={props.readme}>
      {(readme) => {
        const link = () =>
          `${repoAddress(props.repo)}/src/${props.point.kind}/${encodePath(props.point.name)}/${readme().link}`;
        return (
          <section class="sheet readme" aria-label={readme().name}>
            <header>
              <Icon name="file" />
              <span>
                <a href={link()}>{readme().name}</a>
              </span>
              <span />
            </header>
            <Show
              when={readme().html}
              fallback={
                <p class="panel">
                  {t.readmeNotShown({ link: (words) => <a href={link()}>{words}</a> })}
                </p>
              }
            >
              {(html) => <Markdown html={html()} images={readme().images} />}
            </Show>
          </section>
        );
      }}
    </Show>
  );
}
