import * as t from '#texts/rendered';
import { createEffect } from 'solid-js';

/**
 * Markdown that the server has turned into HTML and cleaned. This is the only place in the
 * interface that puts HTML into a page, and the linter keeps it that way: everything else that
 * comes from a repository is text. Give it nothing but a field that docs/WEB.md calls HTML.
 */
export function Rendered(props: { html: string }) {
  let place!: HTMLDivElement;
  createEffect(
    () => props.html,
    () => word(place),
  );
  // eslint-disable-next-line no-restricted-syntax, solid/no-innerhtml
  return <div class="rendered" ref={(el) => (place = el)} innerHTML={props.html} />;
}

const ALERTS: Record<string, string> = {
  note: t.note,
  tip: t.tip,
  important: t.important,
  warning: t.warning,
  caution: t.caution,
};

/**
 * Puts the few words that `pkg/markdown` adds itself, in English, into the language of the interface.
 * The server knows no language. Its classes say what each element is, and content cannot bring them.
 */
function word(place: HTMLElement) {
  const label = (el: Element, text: string) => el.setAttribute('aria-label', text);
  const has = (el: Element) => (name: string) => el.classList.contains(name);
  for (const el of place.querySelectorAll(
    '.anchor, .table, .task input, .alert-title, .remote-image, .footnote-ref, .footnotes, .footnote-back',
  )) {
    const is = has(el);
    if (is('anchor'))
      label(el, t.linkToSection({ section: el.parentElement?.textContent.trim() ?? '' }));
    else if (is('table')) label(el, t.table);
    else if (is('alert-title')) {
      const kind = Object.keys(ALERTS).find(has(el.parentElement!));
      if (kind) el.textContent = ALERTS[kind]!;
    } else if (is('remote-image')) {
      // Without a description it says the host. In a link the description stands alone.
      const [, host, about] = /^(?:image from (.*)|image: ([^]*))$/i.exec(el.textContent) ?? [];
      if (host) el.textContent = t.imageFrom({ host });
      else if (about && el.localName === 'a') el.textContent = t.image({ about });
    } else if (is('footnote-ref')) label(el, t.footnote({ number: el.textContent }));
    else if (is('footnotes')) label(el, t.footnotes);
    else if (is('footnote-back'))
      label(el, t.backToReference({ number: /[\d-]+$/.exec(el.ariaLabel ?? '')?.[0] ?? '' }));
    else label(el, el.hasAttribute('checked') ? t.done : t.notDone);
  }
}
