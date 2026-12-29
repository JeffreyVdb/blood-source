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

/** Route groups whose non-entry chunks the server preloads via `Link: rel=modulepreload`. */
const EARLY_GROUPS: Record<string, string[]> = {
  start: ['src/features/start/StartPage.tsx'],
  repo: REPOSITORY,
  dir: ['src/features/repository/RepoFrame.tsx', 'src/features/source/SourcePage.tsx'],
  file: [
    'src/features/repository/RepoFrame.tsx',
    'src/features/source/SourcePage.tsx',
    'src/features/file/FileView.tsx',
  ],
  commits: ['src/features/repository/RepoFrame.tsx', 'src/features/commits/CommitsPage.tsx'],
  commit: ['src/features/repository/RepoFrame.tsx', 'src/features/commit/CommitPage.tsx'],
  blame: ['src/features/repository/RepoFrame.tsx', 'src/features/blame/BlamePage.tsx'],
  issues: ['src/features/repository/RepoFrame.tsx', 'src/features/issues/IssuesPage.tsx'],
  pulls: ['src/features/repository/RepoFrame.tsx', 'src/features/merges/MergesPage.tsx'],
};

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
    early(EARLY_GROUPS, new URL('../build/web-early.json', import.meta.url)),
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
    // One cached stylesheet eliminates post-JS CSS waterfalls across every route.
    cssCodeSplit: false,
    // The content policy allows no fonts from data: addresses, and files with a hash are cached for good.
    assetsInlineLimit: 0,
    modulePreload: { polyfill: false },
    // The first script names the files of all pages. Short names without words make it 0.4 KB smaller.
    rolldownOptions: {
      output: {
        hashCharacters: 'base36',
        chunkFileNames: 'assets/[hash:7].js',
        assetFileNames: 'assets/[hash:7][extname]',
        codeSplitting: {
          groups: [
            {
              name: 'entry',
              priority: 100,
              tags: ['$initial'],
            },
            {
              name: 'common',
              priority: 30,
              test: /\/(app\/(Answered|Awaited|Page|use-page|repo|size|addresses)|api\/patient|design\/(Time|Shape|Empty|near|sizes))\./,
            },
            {
              name: 'start',
              priority: 20,
              test: /\/(features\/start\/(StartPage|Aside)|features\/explore\/(ListTools|Repositories)|texts\/start)\./,
            },
            {
              name: 'repo',
              priority: 20,
              test: /\/(features\/repository\/(RepoFrame|Crumbs|CloneMenu|RefSwitcher)|features\/source\/(HomePage|SourcePage|Entries|Markdown|SourceTools|LicenceLinks|LastCommitLine|is-picture)|features\/following\/FollowBar|design\/(CopyButton|copy)|texts\/(repository|source|following))\./,
            },
            {
              name: 'file',
              priority: 18,
              test: /\/(features\/file\/|design\/(Code|lines)\.|texts\/(file|lines|sizes)\.)/,
            },
            {
              name: 'commits',
              priority: 18,
              test: /\/(features\/commits\/(CommitsPage|CommitList|CommitRows|CommitRow|draw|lanes|loaded)|texts\/commits)\./,
            },
            {
              name: 'commit',
              priority: 18,
              test: /\/(features\/commit\/|features\/diff\/|features\/merges\/standing\.|features\/actions\/look-again\.|design\/(Pieces|Dialog|Picker)\.|texts\/(commit|diff)\.)/,
            },
            {
              name: 'blame',
              priority: 18,
              test: /\/(features\/blame\/|texts\/blame\.)/,
            },
          ],
        },
      },
    },
  },
  test: { testTimeout: 45_000, environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'] },
});
