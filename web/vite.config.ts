import solid from '@solidjs/vite-plugin';
import { defineConfig } from 'vitest/config';
import { budget } from './build/budget.ts';
import { early } from './build/early.ts';
import { fixedFiles } from './build/fixed-files.ts';

/** The server that `npm run dev` passes /api on to. */
const server = process.env.BLOOD_SOURCE_URL ?? 'http://127.0.0.1:3000';

/** What the router loads for `/{owner}/{repo}`. */
const REPOSITORY = ['src/features/repository/RepoFrame.tsx', 'src/features/source/HomePage.tsx'];

export default defineConfig({
  plugins: [
    solid(),
    fixedFiles(),
    early(REPOSITORY),
    budget([
      { name: 'the start page', modules: ['src/features/start/StartPage.tsx'], maxKilobytes: 48 },
      { name: 'the first page of a repository', modules: REPOSITORY, maxKilobytes: 60 },
    ]),
  ],
  server: {
    proxy: {
      '/api': server,
      '/user/oauth2': server,
      // Files as they are.
      '^/[^/]+/[^/]+/(raw|media|archive)/': server,
    },
    // The design system lives beside this directory, in ui/.
    fs: { allow: ['..'] },
  },
  build: {
    target: 'baseline-widely-available',
    // The content policy allows no fonts from data: addresses, and files with a hash are cached for good.
    assetsInlineLimit: 0,
    modulePreload: { polyfill: false },
  },
  test: { environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'] },
});
