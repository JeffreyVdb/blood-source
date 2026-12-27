/**
 * Markdown that the server has turned into HTML and cleaned. This is the only place in the
 * interface that puts HTML into a page, and the linter keeps it that way: everything else that
 * comes from a repository is text. Give it nothing but a field that docs/WEB.md calls HTML.
 */
export function Rendered(props: { html: string }) {
  // eslint-disable-next-line no-restricted-syntax, solid/no-innerhtml
  return <div class="rendered" innerHTML={props.html} />;
}
