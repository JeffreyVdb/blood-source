import { fileURLToPath } from 'node:url';
import solid from '@solidjs/vite-plugin';
import { defineConfig } from 'vitest/config';
import { budget } from './build/budget.ts';
import { early } from './build/early.ts';
import { fixedFiles } from './build/fixed-files.ts';
import { shipped } from './build/shipped.ts';

/** The server that `npm run dev` passes /api on to. */
const server = process.env.BLOOD_SOURCE_URL ?? 'http://127.0.0.1:3000';

/** What the router loads for `/{owner}/{repo}`. */
const REPOSITORY = ['src/features/repository/RepoFrame.tsx', 'src/features/source/HomePage.tsx'];

/**
 * `BLOOD_SOURCE_TEXTS=../build/texts-en-XA` builds with the texts of a made-up language, which
 * `scripts/pack-i18n --made-up` writes for the tests.
 */
const texts = process.env.BLOOD_SOURCE_TEXTS;
/** Kilobytes on top of a budget for another language: its words are often a third longer. */
const longer = texts ? 2 : 0;
const inPlace = (path: string) => fileURLToPath(new URL(path, import.meta.url));

export default defineConfig({
  resolve: {
    alias: texts
      ? [
          { find: /^#texts\/(.*)$/, replacement: `${inPlace(texts)}/$1.ts` },
          { find: /^#app\/(.*)$/, replacement: `${inPlace('src/app')}/$1.ts` },
        ]
      : [],
  },
  plugins: [
    solid(),
    fixedFiles(),
    // Next to web/dist, so that it is not served.
    shipped(new URL('../build/shipped-packages.json', import.meta.url)),
    early(REPOSITORY),
    process.env.BLOOD_SOURCE_BUDGET === '1' &&
      budget([
        {
          name: 'the start page',
          modules: ['src/features/start/StartPage.tsx'],
          maxKilobytes: 54 + longer,
        },
        { name: 'the first page of a repository', modules: REPOSITORY, maxKilobytes: 62 + longer },
      ]),
  ],
  server: {
    proxy: {
      '/api': server,
      '/user/oauth2': server,
      '/licences.txt': server,
      // Files as they are.
      '^/[^/]+/[^/]+/(raw|media|archive|wiki/raw)/': server,
    },
    // The design system lives beside this directory, in ui/.
    fs: { allow: ['..'] },
  },
  build: {
    reportCompressedSize: false,
    target: 'baseline-widely-available',
    // The content policy allows no fonts from data: addresses, and files with a hash are cached for good.
    assetsInlineLimit: 0,
    modulePreload: { polyfill: false },
    // The first script names the files of all pages. Short names without words make it 0.4 KB smaller.
    rolldownOptions: {
      output: {
        hashCharacters: 'base36',
        chunkFileNames: 'assets/[hash:7].js',
        assetFileNames: 'assets/[hash:7][extname]',
      },
    },
  },
  test: { testTimeout: 45_000, environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'] },
});
