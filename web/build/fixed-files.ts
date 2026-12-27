import { readFileSync } from 'node:fs';
import { extname } from 'node:path';
import type { Plugin } from 'vite';

/**
 * Files that browsers look for under a fixed name, and the files of ui/ they come from.
 * Everything else gets a hash in its name and lands in /assets/.
 */
export const FILES: Record<string, string> = {
  'favicon.ico': 'brand/favicon.ico',
  'app.webmanifest': 'app.webmanifest',
  'brand/favicon.svg': 'brand/favicon.svg',
  'brand/apple-touch-icon.png': 'brand/apple-touch-icon.png',
  'brand/icon-192.png': 'brand/icon-192.png',
  'brand/icon-512.png': 'brand/icon-512.png',
};

const TYPES: Record<string, string> = {
  '.ico': 'image/x-icon',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
  '.webmanifest': 'application/manifest+json',
};

const read = (source: string) => readFileSync(new URL(`../../ui/${source}`, import.meta.url));

export function fixedFiles(): Plugin {
  return {
    name: 'fixed-files',
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const name = (request.url ?? '').slice(1);
        const source = Object.hasOwn(FILES, name) ? FILES[name] : undefined;
        if (!source) return next();
        response.setHeader('Content-Type', TYPES[extname(source)] ?? 'application/octet-stream');
        response.end(read(source));
      });
    },
    generateBundle() {
      for (const [fileName, source] of Object.entries(FILES)) {
        this.emitFile({ type: 'asset', fileName, source: read(source) });
      }
    },
  };
}
