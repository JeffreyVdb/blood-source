import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import type { Plugin } from 'vite';

/** Modules without a file: what the tools of the build put into the bundle themselves. */
const HELPERS: Record<string, string> = {
  '\0vite/': 'node_modules/vite',
  '\0rolldown/': 'node_modules/rolldown',
};

/**
 * Writes down whose packages have code in the bundle. scripts/pack-notices makes
 * THIRD-PARTY-NOTICES.md from it. What is only installed, or left out by the build, is not in it.
 */
export function shipped(list: URL): Plugin {
  let root = '';
  return {
    name: 'shipped',
    apply: 'build',
    configResolved(config) {
      root = config.root;
    },
    generateBundle(_options, bundle) {
      const found = new Set<string>();
      const add = (id: string) => {
        const helper = Object.keys(HELPERS).find((start) => id.startsWith(start));
        const inside = id.lastIndexOf('/node_modules/');
        if (helper) {
          found.add(HELPERS[helper] ?? '');
        } else if (inside >= 0) {
          const [scope, name] = id.slice(inside + '/node_modules/'.length).split('/');
          const own = scope?.startsWith('@') ? `${scope}/${name}` : scope;
          found.add(`${id.slice(root.length + 1, inside)}/node_modules/${own}`.replace(/^\//, ''));
        } else if (id.startsWith('\0')) {
          this.error(`Whose code is ${JSON.stringify(id)}? Say it in web/build/shipped.ts.`);
        }
      };
      for (const file of Object.values(bundle)) {
        if (file.type === 'chunk') {
          for (const [id, module] of Object.entries(file.modules)) {
            if (module.renderedLength > 0) add(id);
          }
        } else {
          // Style sheets, fonts and pictures, by the files they come from.
          for (const from of file.originalFileNames) add(join(root, from));
        }
      }
      const packages = [...found].sort().map((path) => {
        const about = JSON.parse(readFileSync(join(root, path, 'package.json'), 'utf8')) as Record<
          string,
          string
        >;
        return { path, name: about.name, version: about.version, licence: about.license };
      });
      mkdirSync(dirname(list.pathname), { recursive: true });
      writeFileSync(list, `${JSON.stringify(packages, null, 2)}\n`);
    },
  };
}
