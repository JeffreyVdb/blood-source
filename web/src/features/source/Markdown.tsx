import { useLocation } from '@solidjs/router';
import { createEffect, Show } from 'solid-js';
import type { Point, Repo } from '../../api/shapes';
import type { Readme as ReadmeData } from '../../api/shapes-source';
import { encodePath, repoAddress } from '../../app/addresses';
import { Icon } from '../../design/Icon';
import { Rendered } from '../../design/Rendered';

/** Files as they are come from the server, not from a page of the interface. */
const FILES = /^\/[^/]+\/[^/]+\/(raw|media|archive)\//;
/** The server puts this before the name of every heading, so that none is taken for one of ours. */
const PREFIX = 'user-content-';

/** Markdown with links that work: to its headings, to other pages here, and to files. */
export function Markdown(props: { html: string }) {
  const location = useLocation();
  let box: HTMLElement | undefined;
  createEffect(
    () => props.html,
    () => {
      for (const link of box?.querySelectorAll('a') ?? [])
        if (FILES.test(link.getAttribute('href') ?? '')) link.rel = 'external';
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
    <div class="markdown" ref={(element) => (box = element)}>
      <Rendered html={props.html} />
    </div>
  );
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
              <a href={link()}>{readme().name}</a>
            </header>
            <Show
              when={readme().html}
              fallback={
                <p class="panel">
                  It can't be shown here. <a href={link()}>Open the file</a>
                </p>
              }
            >
              {(html) => <Markdown html={html()} />}
            </Show>
          </section>
        );
      }}
    </Show>
  );
}
