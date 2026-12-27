import solid from '@solidjs/vite-plugin';
import { defineConfig } from 'vitest/config';
import { budget } from './build/budget.ts';
import { fixedFiles } from './build/fixed-files.ts';

/** The server that `npm run dev` passes /api on to. */
const server = process.env.BLOOD_SOURCE_URL ?? 'http://127.0.0.1:3000';

export default defineConfig({
  plugins: [
    solid(),
    fixedFiles(),
    budget({ firstPage: 'src/features/start/StartPage.tsx', maxKilobytes: 40 }),
  ],
  server: {
    proxy: { '/api': server, '/user/oauth2': server },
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
