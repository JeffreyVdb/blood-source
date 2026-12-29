import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import type { Plugin } from 'vite';
import { withImports } from './chunks.ts';

/**
 * Writes `build/web-early.json`, mapping route families to the non-entry JS chunks they need so the
 * server can emit route-specific `Link: rel=modulepreload` headers instead of forcing every URL to
 * preload repository home chunks.
 */
export function early(groups: Record<string, string[]>, target: URL): Plugin {
  return {
    name: 'early',
    apply: 'build',
    writeBundle(_options, bundle) {
      const manifest: Record<string, string[]> = {};
      for (const [name, modules] of Object.entries(groups)) {
        const chunks = withImports(bundle, modules, (missing) => this.error(missing));
        manifest[name] = chunks
          .filter((chunk) => !chunk.isEntry && chunk.code.trim().length > 0)
          .map((chunk) => `/${chunk.fileName}`)
          .sort();
      }
      const path = fileURLToPath(target);
      mkdirSync(dirname(path), { recursive: true });
      writeFileSync(path, `${JSON.stringify(manifest, null, 2)}\n`);
    },
  };
}
