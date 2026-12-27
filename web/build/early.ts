import type { Plugin } from 'vite';
import { withImports } from './chunks.ts';

/**
 * Lets the browser fetch the code of the pages that most people open together with the entry, and
 * not only when the entry has run and knows which page it is. That saves one trip to the server.
 */
export function early(modules: string[]): Plugin {
  return {
    name: 'early',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(html, { bundle }) {
        if (!bundle) return [];
        const chunks = withImports(bundle, modules, (missing) => {
          throw new Error(missing);
        });
        return chunks
          .map((chunk) => `/${chunk.fileName}`)
          .filter((address) => !html.includes(address))
          .map((href) => ({
            tag: 'link',
            attrs: { rel: 'modulepreload', crossorigin: true, href },
          }));
      },
    },
  };
}
