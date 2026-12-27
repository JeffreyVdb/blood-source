import { gzipSync } from 'node:zlib';
import type { Plugin } from 'vite';

interface Options {
  /** The module of the page behind `/`, which loads right after the entry. */
  firstPage: string;
  /** Raise it only with a reason, written down beside the number. */
  maxKilobytes: number;
}

/** Fails the build when the JavaScript of the first page, compressed with gzip, is over budget. */
export function budget({ firstPage, maxKilobytes }: Options): Plugin {
  return {
    name: 'budget',
    apply: 'build',
    generateBundle(_options, bundle) {
      const chunks = Object.values(bundle).filter((file) => file.type === 'chunk');
      const start = chunks.filter(
        (chunk) => chunk.isEntry || chunk.facadeModuleId?.endsWith(firstPage),
      );
      if (start.length < 2) this.error(`No chunk of its own for ${firstPage}. Update the budget.`);

      const first = new Set(start);
      for (const chunk of first) {
        for (const other of chunks) if (chunk.imports.includes(other.fileName)) first.add(other);
      }
      const bytes = [...first].reduce((sum, chunk) => sum + gzipSync(chunk.code).length, 0);
      const size = `JavaScript of the first page: ${(bytes / 1024).toFixed(1)} KB with gzip, of ${maxKilobytes} KB`;
      if (bytes > maxKilobytes * 1024) this.error(`${size}. That is over budget.`);
      this.info(size);
    },
  };
}
