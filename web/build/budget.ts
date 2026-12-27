import { gzipSync } from 'node:zlib';
import type { Plugin } from 'vite';
import { withImports } from './chunks.ts';

interface Page {
  /** What it is called in the output. */
  name: string;
  /** The modules that the router loads for it, beside the entry. */
  modules: string[];
  /** Raise it only with a reason, written down in docs/PERFORMANCE.md. */
  maxKilobytes: number;
}

/** Fails the build when the JavaScript of a page, compressed with gzip, is over its budget. */
export function budget(pages: Page[]): Plugin {
  return {
    name: 'budget',
    apply: 'build',
    generateBundle(_options, bundle) {
      const over: string[] = [];
      for (const { name, modules, maxKilobytes } of pages) {
        const chunks = withImports(bundle, modules, (missing) => this.error(missing));
        const bytes = chunks.reduce((sum, chunk) => sum + gzipSync(chunk.code).length, 0);
        const size = `JavaScript of ${name}: ${(bytes / 1024).toFixed(1)} KB with gzip, of ${maxKilobytes} KB`;
        if (bytes > maxKilobytes * 1024) over.push(size);
        this.info(size);
      }
      if (over.length > 0) this.error(`Over budget. ${over.join('. ')}.`);
    },
  };
}
